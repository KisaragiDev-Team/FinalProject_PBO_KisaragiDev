"""Provider contracts, polymorphism, factory selection and notifications."""

from __future__ import annotations

import io
import urllib.error

import pytest

from app.core.exceptions import ConfigurationError, NotificationError
from app.domain.interfaces import (
    BaseContainerProvider,
    BaseNotificationProvider,
    BaseSchedulerProvider,
    BaseSystemProvider,
)
from app.domain.models import Notification
from app.infrastructure.providers import factory
from app.infrastructure.providers.container import MockDockerProvider, RealDockerProvider
from app.infrastructure.providers.notification import (
    ConsoleNotificationProvider,
    TelegramNotificationProvider,
)
from app.infrastructure.providers.package import (
    ArchPacmanProvider,
    MockPackageManagerProvider,
    WindowsPackageManagerProvider,
)
from app.infrastructure.providers.scheduler import MockSchedulerProvider, SystemdSchedulerProvider
from app.infrastructure.providers.service import MockServiceProvider, SystemdServiceProvider
from app.infrastructure.providers.system import (
    ArchSystemProvider,
    MockSystemProvider,
    WindowsSystemProvider,
)
from app.services.monitoring import MonitoringService
from app.services.notifications import NotificationManager


def test_abstract_interfaces_cannot_be_instantiated():
    for base in (
        BaseSystemProvider,
        BaseContainerProvider,
        BaseSchedulerProvider,
        BaseNotificationProvider,
    ):
        with pytest.raises(TypeError):
            base()  # type: ignore[abstract]


def test_provider_mode_validation(monkeypatch):
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "mock")
    assert factory.provider_mode() == "mock"
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "auto")
    assert factory.provider_mode() == "auto"
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "real")
    assert factory.provider_mode() == "real"
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "anything")
    with pytest.raises(ConfigurationError):
        factory.provider_mode()


def test_factory_mock_mode_returns_explicit_mocks(monkeypatch):
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "mock")
    assert isinstance(factory.system_provider(), MockSystemProvider)
    assert isinstance(factory.package_manager_provider(), MockPackageManagerProvider)
    assert isinstance(factory.container_provider(), MockDockerProvider)
    assert isinstance(factory.service_provider(), MockServiceProvider)
    assert isinstance(factory.scheduler_provider(), MockSchedulerProvider)
    assert factory.system_provider().mode == "mock"


def test_factory_linux_real_mode(monkeypatch):
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "auto")
    monkeypatch.setattr(factory.platform, "system", lambda: "Linux")
    assert isinstance(factory.system_provider(), ArchSystemProvider)
    assert isinstance(factory.package_manager_provider(), ArchPacmanProvider)
    assert isinstance(factory.container_provider(), RealDockerProvider)
    assert isinstance(factory.service_provider(), SystemdServiceProvider)
    assert isinstance(factory.scheduler_provider(), SystemdSchedulerProvider)


def test_factory_windows_auto_mode(monkeypatch):
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "auto")
    monkeypatch.setattr(factory.platform, "system", lambda: "Windows")
    assert isinstance(factory.system_provider(), WindowsSystemProvider)
    assert isinstance(factory.package_manager_provider(), WindowsPackageManagerProvider)
    assert isinstance(factory.container_provider(), RealDockerProvider)
    # systemd does not exist on Windows; service/scheduler stay explicit mocks.
    assert isinstance(factory.service_provider(), MockServiceProvider)
    assert isinstance(factory.scheduler_provider(), MockSchedulerProvider)
    assert not factory.package_manager_provider().is_available()


def test_mock_system_provider_snapshot_and_metrics():
    provider = MockSystemProvider()
    metrics = provider.get_metrics()
    assert metrics.is_collectable
    assert 0 <= metrics.cpu_percent <= 100
    snapshot = provider.get_snapshot()
    assert snapshot["mock"] is True
    assert snapshot["kernel"]["installed"] == provider._package_manager.installed_kernel()
    assert snapshot["memory"]["total"] == metrics.memory_total_bytes
    assert provider.mode == "mock"


def test_mock_docker_provider_polymorphism():
    providers = [MockDockerProvider(), MockDockerProvider()]
    for provider in providers:
        assert isinstance(provider, BaseContainerProvider)
        assert provider.health_status()["mode"] == "mock"
        names = {item["Names"] for item in provider.list_containers()}
        assert names == {"mock-homelab", "mock-database"}


def test_mock_service_provider_state_changes():
    provider = MockServiceProvider()
    assert provider.status("unit")["ActiveState"] == "active"
    provider.disable("unit")
    assert provider.status("unit")["UnitFileState"] == "disabled"
    provider.set_enabled_now("unit", False)
    assert provider.status("unit")["ActiveState"] == "inactive"
    provider.enable("unit")
    provider.set_enabled_now("unit", True)
    provider.restart("unit")
    assert provider.status("unit")["ActiveState"] == "active"


@pytest.fixture()
def scheduler_provider():
    MockSchedulerProvider.reset()
    yield MockSchedulerProvider()
    MockSchedulerProvider.reset()


def test_mock_scheduler_provider_shared_state(scheduler_provider):
    unit = "homelab-manager-arch.timer"
    info = scheduler_provider.show_unit(unit, ["ActiveState", "TimersCalendar", "DropInPaths"])
    assert info["ActiveState"] == "active"
    assert "06:00:00" in info["TimersCalendar"]
    assert info["DropInPaths"] == ""

    content = "[Timer]\nOnCalendar=*-*-* 04:15:00 Asia/Jakarta\n"
    path = scheduler_provider.write_dropin(unit, content)
    assert path.endswith("50-dashboard.conf")
    assert scheduler_provider.has_dropin(unit)

    # The factory builds a fresh provider per call; state must be shared.
    other = MockSchedulerProvider()
    assert other.has_dropin(unit)
    refreshed = other.show_unit(unit, ["TimersCalendar", "DropInPaths"])
    assert "04:15:00" in refreshed["TimersCalendar"]
    assert refreshed["DropInPaths"].endswith("50-dashboard.conf")

    scheduler_provider.set_enabled_now(unit, False)
    assert other.show_unit(unit, ["ActiveState", "UnitFileState"]) == {
        "ActiveState": "inactive",
        "UnitFileState": "disabled",
    }


def test_notification_manager_broadcast_and_error_isolation():
    lines: list[str] = []

    class BrokenChannel(BaseNotificationProvider):
        name = "broken"

        def send(self, notification: Notification) -> bool:
            raise NotificationError("network down")

    manager = NotificationManager(
        [ConsoleNotificationProvider(lines.append), BrokenChannel()]
    )
    assert manager.channel_names == ["console", "broken"]
    result = manager.broadcast(Notification("update", "3 updates available"))
    assert result == {"console": True, "broken": False}
    assert lines == ["[notify:update] 3 updates available"]
    assert len(manager.last_errors) == 1
    assert manager.last_errors[0]["channel"] == "broken"
    assert manager.last_errors[0]["error"] == "network down"

    with pytest.raises(ValueError):
        manager.add_channel(ConsoleNotificationProvider())
    with pytest.raises(TypeError):
        manager.add_channel(object())  # type: ignore[arg-type]


def test_notification_manager_without_channels_reports_error():
    manager = NotificationManager()
    assert manager.broadcast(Notification("update", "hello")) == {}
    assert manager.last_errors[-1]["error"] == "no notification channels configured"


def test_telegram_provider_sanitizes_token_errors(monkeypatch):
    token = "123456:super-secret-token"
    provider = TelegramNotificationProvider(token, "42")

    def fake_urlopen(request, timeout):  # noqa: ARG001
        raise urllib.error.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            hdrs=None,
            fp=io.BytesIO(f"bad token {token} rejected".encode()),
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(NotificationError) as excinfo:
        provider.send(Notification("update", "message"))
    message = str(excinfo.value)
    assert token not in message
    assert "401" in message


def test_telegram_provider_from_env_file(tmp_path):
    config = tmp_path / "telegram.env"
    config.write_text(
        "TELEGRAM_BOT_TOKEN=abc\nTELEGRAM_CHAT_ID=99\nTELEGRAM_SILENT=true\n",
        encoding="utf-8",
    )
    provider = TelegramNotificationProvider.from_env_file(config)
    assert provider.name == "telegram"
    assert provider._silent is True  # noqa: SLF001

    with pytest.raises(NotificationError):
        TelegramNotificationProvider.from_env_file(tmp_path / "missing.env")
    with pytest.raises(NotificationError):
        TelegramNotificationProvider("", "42")


def test_monitoring_service_composes_providers():
    service = MonitoringService(MockSystemProvider(), MockDockerProvider(), MockServiceProvider())
    snapshot = service.system_snapshot()
    assert snapshot["provider_mode"] == "mock"
    assert snapshot["system_provider_mode"] == "mock"
    assert service.metrics().is_collectable
    health = service.container_health()
    assert health["available"] is True and health["mode"] == "mock"
    assert service.service_status().status.value == "ok"
    overview = service.server_overview()
    assert overview["overall_status"] == "ok"
    assert {item["name"] for item in overview["services"]} == {
        "homelab-manager-web.service",
        "docker",
    }
