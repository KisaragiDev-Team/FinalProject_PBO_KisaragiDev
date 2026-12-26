from pathlib import Path

import pytest

from app.core.exceptions import BackupError, ProviderUnavailableError
from app.domain.models import BackupArchive, SystemMetrics
from app.infrastructure.database.metrics_repository import MetricsRepository
from app.infrastructure.providers.container import MockDockerProvider
from app.infrastructure.providers.factory import container_provider, provider_mode
from app.infrastructure.providers.service import MockServiceProvider


def test_system_metrics_rejects_negative_values():
    with pytest.raises(ValueError):
        SystemMetrics(cpu_percent=-1, memory_used_bytes=1, memory_total_bytes=2, disk_used_bytes=1, disk_total_bytes=2, uptime_seconds=1)


def test_backup_archive_validates_kind_and_size():
    archive = BackupArchive(name="backup-test.tar.zst", kind="daily", size_bytes=12, sha256_status="verified")
    assert archive.name.endswith(".tar.zst")
    with pytest.raises(ValueError):
        BackupArchive(name="bad", kind="other", size_bytes=1, sha256_status="verified")


def test_mock_docker_provider_is_explicit_and_polymorphic():
    provider = MockDockerProvider()
    assert provider.health_status()["mode"] == "mock"
    assert len(provider.list_containers()) == 2


def test_mock_service_provider():
    provider = MockServiceProvider()
    status = provider.status("homelab-manager-web.service")
    assert status["mode"] == "mock"
    assert status["ActiveState"] == "active"


def test_provider_factory_mock_mode(monkeypatch):
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "mock")
    assert provider_mode() == "mock"
    assert container_provider().health_status()["mode"] == "mock"


def test_metrics_repository_crud(tmp_path: Path):
    repository = MetricsRepository(tmp_path / "metrics.sqlite")
    repository.initialize()
    repository.replace_sample(100, 25.5, 400, 1000)
    assert repository.latest() == (100, 25.5, 400, 1000)
    repository.prune(101)
    assert repository.latest() is None


def test_custom_exceptions_are_distinct():
    assert issubclass(BackupError, Exception)
    assert issubclass(ProviderUnavailableError, Exception)
