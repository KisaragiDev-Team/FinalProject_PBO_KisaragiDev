"""Service-layer behaviour: monitoring, metrics, updates, scheduler, backups."""

from __future__ import annotations

import hashlib
import io
import json
import pathlib
import tarfile
import threading
import time
from types import SimpleNamespace

import pytest
import zstandard

from app.core.exceptions import ProviderUnavailableError
from app.domain.interfaces import BaseSystemProvider
from app.domain.models import HealthStatus, Notification, SystemMetrics
from app.infrastructure.database.metrics_repository import MetricsRepository
from app.infrastructure.providers.container import MockDockerProvider
from app.infrastructure.providers.notification import ConsoleNotificationProvider
from app.infrastructure.providers.scheduler import MockSchedulerProvider
from app.infrastructure.providers.service import MockServiceProvider
from app.infrastructure.providers.system import MockSystemProvider
from app.services import backups, manager, metrics, restore, runner, scheduler_svc, transfer, updates
from app.services.monitoring import MonitoringService
from app.services.notifications import NotificationManager


# ---------------------------------------------------------------------------
# Monitoring / metrics
# ---------------------------------------------------------------------------
class FailingContainer(MockDockerProvider):
    def health_status(self):
        raise ProviderUnavailableError("docker daemon not reachable")


class FailingService(MockServiceProvider):
    def status(self, unit: str):
        raise ProviderUnavailableError("systemd user bus unavailable")


def test_monitoring_service_handles_unavailable_providers():
    service = MonitoringService(MockSystemProvider(), FailingContainer(), FailingService())
    assert service.container_health() == {
        "available": False,
        "mode": "real",
        "error": "docker daemon not reachable",
        "containers": 0,
    }
    status = service.service_status()
    assert status.status is HealthStatus.UNAVAILABLE
    assert "systemd" in status.detail
    overview = service.server_overview()
    assert overview["overall_status"] == "unavailable"


class BrokenProvider(BaseSystemProvider):
    @property
    def mode(self) -> str:
        return "real"

    def get_metrics(self) -> SystemMetrics:
        raise ProviderUnavailableError("boom")

    def get_system_info(self) -> dict:
        return {"hostname": "x", "platform": "test"}

    def get_snapshot(self) -> dict:
        return {}


class NoCpuProvider(BaseSystemProvider):
    @property
    def mode(self) -> str:
        return "real"

    def get_metrics(self) -> SystemMetrics:
        return SystemMetrics(None, 1, 2, 1, 2, 1)

    def get_system_info(self) -> dict:
        return {}

    def get_snapshot(self) -> dict:
        return {}


def test_metrics_store_collects_and_serves_history(tmp_path):
    store = metrics.MetricsStore(
        path=tmp_path / "metrics.sqlite",
        interval=3600,
        retention_days=7,
        provider=MockSystemProvider(),
    )
    store.init_db()
    assert store.latest() is None
    assert store.sample_once() is True
    latest = store.latest()
    assert latest is not None
    assert latest["cpu"] > 0
    assert latest["mem"] is not None and 0 < latest["mem"] < 100

    series = store.series("1h")
    assert series["available"] is True
    assert series["range"] == "1h"
    assert len(series["points"]) == 1
    point = series["points"][0]
    assert point["samples"] == 1
    assert point["mem_total"] > 0
    assert series["reason"] is None

    assert store.series("bad")["range"] == "1h"


def test_metrics_store_skips_unavailable_or_incomplete_samples(tmp_path):
    for provider in (BrokenProvider(), NoCpuProvider()):
        store = metrics.MetricsStore(
            path=tmp_path / "metrics.sqlite",
            interval=3600,
            retention_days=7,
            provider=provider,
            repository=MetricsRepository(tmp_path / "metrics.sqlite"),
        )
        store.init_db()
        assert store.sample_once() is False
        assert store.latest() is None


def test_metrics_store_start_stop_is_idempotent(tmp_path):
    store = metrics.MetricsStore(
        path=tmp_path / "metrics.sqlite",
        interval=3600,
        retention_days=7,
        provider=MockSystemProvider(),
    )
    store.start()
    store.start()
    store.stop()
    assert store.latest() is not None


# ---------------------------------------------------------------------------
# Update results / incidents
# ---------------------------------------------------------------------------
def test_updates_snapshot_normalizes_results_and_incidents(monkeypatch):
    state = {
        "arch": {
            "checked_at": "2026-12-26T00:00:00+00:00",
            "ok": True,
            "official": [{"name": "linux"}],
            "aur": [],
            "official_count": 1,
            "aur_count": 0,
        },
        "docker": {
            "checked_at": "2026-12-26T00:00:00+00:00",
            "ok": False,
            "error": "registry timeout",
            "updates": [],
        },
    }
    monkeypatch.setattr(manager, "load_state", lambda: state)
    snapshot = updates.snapshot()
    assert snapshot["arch"]["status"] == "ok"
    assert snapshot["arch"]["result"] == {
        "status": "ok",
        "update_count": 1,
        "has_updates": True,
    }
    assert snapshot["docker"]["status"] == "error"
    assert snapshot["docker"]["result"]["status"] == "unavailable"
    assert [item["source"] for item in snapshot["incidents"]] == ["docker"]
    assert snapshot["incidents"][0]["severity"] == "critical"
    assert snapshot["state_error"] is None


def test_updates_snapshot_handles_missing_state(monkeypatch):
    monkeypatch.setattr(manager, "load_state", lambda: {"_error": "state file not found"})
    snapshot = updates.snapshot()
    assert snapshot["arch"]["status"] == "never"
    assert snapshot["arch"]["result"]["status"] == "unavailable"
    assert snapshot["incidents"] == []
    assert snapshot["state_error"] == "state file not found"


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------
@pytest.fixture()
def mock_scheduler(monkeypatch):
    MockSchedulerProvider.reset()
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "mock")
    yield MockSchedulerProvider()
    MockSchedulerProvider.reset()


def test_validate_schedule(mock_scheduler):
    daily = scheduler_svc.validate_schedule("daily", "03:30", None)
    assert daily["calendar"] == "*-*-* 03:30:00 Asia/Jakarta"
    weekly = scheduler_svc.validate_schedule("weekly", "07:05", "monday")
    assert weekly["calendar"] == "Mon *-*-* 07:05:00 Asia/Jakarta"
    parsed = scheduler_svc._parse_calendar(weekly["calendar"])
    assert parsed == {"frequency": "weekly", "time": "07:05", "weekday": "monday"}
    parsed_daily = scheduler_svc._parse_calendar(daily["calendar"])
    assert parsed_daily["frequency"] == "daily"

    for frequency, time_value, weekday in (
        ("hourly", "03:30", None),
        ("daily", "24:00", None),
        ("daily", "3:30", None),
        ("weekly", "03:30", "funday"),
    ):
        with pytest.raises(ValueError):
            scheduler_svc.validate_schedule(frequency, time_value, weekday)


def test_scheduler_snapshot_preview_apply_toggle_in_mock_mode(mock_scheduler):
    snapshot = scheduler_svc.snapshot()
    assert snapshot["provider_mode"] == "mock"
    assert len(snapshot["timers"]) == 4
    assert all(timer["editable"] for timer in snapshot["timers"])

    preview = scheduler_svc.preview_schedule("arch", "daily", "04:15", None)
    assert preview["provider_mode"] == "mock"
    assert preview["proposed"]["calendar"] == "*-*-* 04:15:00 Asia/Jakarta"
    assert preview["current"].startswith("*-*-* 06:00:00")

    with pytest.raises(ValueError):
        scheduler_svc.apply_schedule("arch", "daily", "04:15", None, confirm=False)
    applied = scheduler_svc.apply_schedule("arch", "daily", "04:15", None, confirm=True)
    assert applied["calendar"] == "*-*-* 04:15:00 Asia/Jakarta"
    assert applied["previous"].startswith("*-*-* 06:00:00")
    assert applied["active"] is True
    assert mock_scheduler.has_dropin("homelab-manager-arch.timer") is True

    # A later preview/snapshot sees the edited calendar through shared state.
    later = scheduler_svc.preview_schedule("arch", "daily", "05:00", None)
    assert later["current"] == "*-*-* 04:15:00 Asia/Jakarta"
    snapshot_after = scheduler_svc.snapshot()
    arch = next(item for item in snapshot_after["timers"] if item["key"] == "arch")
    assert arch["schedule"] == "*-*-* 04:15:00 Asia/Jakarta"
    assert arch["has_override"] is True

    with pytest.raises(ValueError):
        scheduler_svc.set_enabled("arch", False, confirm=False)
    disabled = scheduler_svc.set_enabled("arch", False, confirm=True)
    assert disabled["active"] is False
    assert disabled["enabled"] is False

    with pytest.raises(ValueError):
        scheduler_svc.preview_schedule("unknown", "daily", "04:15", None)


# ---------------------------------------------------------------------------
# Backup archives / restore validation / transfer
# ---------------------------------------------------------------------------
def _build_archive(path: pathlib.Path, manifest: dict, files: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    compressor = zstandard.ZstdCompressor()
    with path.open("wb") as raw:
        with compressor.stream_writer(raw) as writer:
            with tarfile.open(fileobj=writer, mode="w|") as archive:
                entries = {"MANIFEST.json": json.dumps(manifest).encode("utf-8"), **files}
                for name, payload in entries.items():
                    info = tarfile.TarInfo(name)
                    info.size = len(payload)
                    info.mode = 0o640
                    archive.addfile(info, io.BytesIO(payload))


@pytest.fixture()
def backup_env(tmp_path, monkeypatch):
    root = tmp_path / "backups"
    (root / "daily").mkdir(parents=True)
    (root / "weekly").mkdir(parents=True)
    monkeypatch.setattr(backups, "active_backup_root", lambda: root)
    monkeypatch.setattr(backups, "allowed_backup_root", lambda _path: True)
    return root


def _sample_archive(root: pathlib.Path, name: str = "backup-test.tar.zst") -> pathlib.Path:
    manifest = {
        "created_at": "2026-12-26T00:00:00+00:00",
        "hostname": "arch",
        "kernel": "6.12.1-arch1-1",
        "compose_files": ["/home/server/proj/docker-compose.yml"],
        "databases": {"app": {"ok": True, "file": "/secret/app.sql", "bytes": 10}},
        "options": {"include_git": True, "secret_key": True},
    }
    files = {
        "compose/proj/docker-compose.yml": b"services: {}\n",
        "env/home/server/proj/.env": b"SECRET=topsecret\n",
    }
    path = root / "daily" / name
    _build_archive(path, manifest, files)
    return path


def test_inspect_archive_and_sidecar_verification(backup_env):
    path = _sample_archive(backup_env)
    summary = backups.inspect_archive(path)
    assert summary["entries"] == 3
    assert summary["top_level"] == ["MANIFEST.json", "compose", "env"]
    assert summary["created_at"] == "2026-12-26T00:00:00+00:00"
    assert summary["manifest"]["options"] == {"include_git": True}
    assert summary["manifest"]["databases"]["app"]["file"] == "app.sql"
    assert "topsecret" not in json.dumps(summary)
    assert backups.manifest_for(path)["hostname"] == "arch"

    assert backups._verify(path)["status"] == "missing_sidecar"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    assert backups._verify(path)["status"] == "verified"
    path.write_bytes(path.read_bytes() + b"x")
    assert backups._verify(path)["status"] == "mismatch"


def test_inspect_archive_rejects_invalid_archives(backup_env, tmp_path):
    garbage = backup_env / "daily" / "backup-bad.tar.zst"
    garbage.write_bytes(b"this is not zstd")
    with pytest.raises(ValueError):
        backups.inspect_archive(garbage)

    empty = backup_env / "daily" / "backup-empty.tar.zst"
    empty.write_bytes(b"")
    with pytest.raises(ValueError):
        backups.inspect_archive(empty)

    path = backup_env / "daily" / "backup-evil.tar.zst"
    _build_archive(
        path,
        {"created_at": "now"},
        {"compose/../../etc/passwd": b"root", "env/home/server/proj/.env": b"x"},
    )
    with pytest.raises(ValueError, match="traversal"):
        backups.inspect_archive(path)

    symlink = backup_env / "daily" / "backup-link.tar.zst"
    compressor = zstandard.ZstdCompressor()
    with symlink.open("wb") as raw:
        with compressor.stream_writer(raw) as writer:
            with tarfile.open(fileobj=writer, mode="w|") as archive:
                payload = b'{"created_at":"now"}'
                info = tarfile.TarInfo("MANIFEST.json")
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))
                link = tarfile.TarInfo("compose/proj/link")
                link.type = tarfile.SYMTYPE
                link.linkname = "/etc/passwd"
                archive.addfile(link)
    with pytest.raises(ValueError, match="symlink"):
        backups.inspect_archive(symlink)


def test_restore_preview_and_operation_plan_use_prefix(backup_env, tmp_path):
    path = _sample_archive(backup_env)
    result = restore.preview("daily", path.name)
    assert result["verified"] == "missing_sidecar"
    assert result["overwrite_risk"] is False
    assert result["databases_available"] is True
    components = {item["key"] for item in result["components"]}
    assert {"compose", "env", "databases"} <= components
    assert any("proxy" not in warning for warning in result["warnings"])

    entry = restore._drop_preview(result["token"])
    manifest = entry["manifest"]
    compose_map = restore._compose_map(manifest)
    staging = tmp_path / "staging"
    staging.mkdir()
    restore._extract_archive(path, staging, lambda _line: None)
    prefix = tmp_path / "root"
    ops = restore._build_operations(staging, compose_map, prefix, lambda _line: None)
    destinations = {dest.relative_to(prefix).as_posix() for _src, dest in ops}
    assert destinations == {
        "home/server/proj/docker-compose.yml",
        "home/server/proj/.env",
    }

    with pytest.raises(ValueError):
        restore._drop_preview(result["token"])
    with pytest.raises(ValueError):
        restore.preview("daily", "../backup-test.tar.zst")


def test_restore_compose_map_rejects_relative_manifest_path():
    with pytest.raises(ValueError):
        restore._compose_map({"compose_files": ["relative/docker-compose.yml"]})
    mapping = restore._compose_map({"compose_files": ["/home/server/proj/docker-compose.yml"]})
    assert "proj" in mapping


def test_restore_destination_validation():
    compose = restore._compose_map({"compose_files": ["/home/server/proj/docker-compose.yml"]})
    assert restore._destination_for("MANIFEST.json", compose) is None
    assert restore._destination_for("sources.tar", compose) is None
    with pytest.raises(ValueError):
        restore._destination_for("compose/unknown/docker-compose.yml", compose)
    with pytest.raises(ValueError):
        restore._destination_for("dockge/../../x", compose)
    with pytest.raises(ValueError):
        restore._destination_for("env/../../etc/passwd", compose)


def test_snapshot_collects_archives_and_marks_retention(backup_env, monkeypatch):
    for index in range(3):
        path = backup_env / "daily" / f"backup-{index}.tar.zst"
        _build_archive(path, {"created_at": "now"}, {"compose/p/docker-compose.yml": b"x"})
        path.touch()
    monkeypatch.setattr(backups, "_config_int", lambda key, default: 1 if key == "keep_daily" else default)
    monkeypatch.setattr(manager, "state_section", lambda _name: {})
    snapshot = backups.snapshot()
    assert snapshot["counts"]["total"] == 3
    assert snapshot["retention"]["over_daily"] == 2
    assert snapshot["verification"]["missing"] == 3
    assert snapshot["latest"] is not None


def test_transfer_upload_and_download_ticket(backup_env, tmp_path, monkeypatch):
    monkeypatch.setattr(transfer, "active_backup_root", lambda: backup_env)
    monkeypatch.setattr(transfer, "allowed_backup_root", lambda _path: True)
    source = _sample_archive(tmp_path / "source", "backup-upload.tar.zst")
    temp = tmp_path / "_upload.part"
    temp.write_bytes(source.read_bytes())
    result = transfer.store_upload(temp, "backup-upload.tar.zst")
    assert result["name"] == "backup-upload.tar.zst"
    assert result["archive"]["entries"] == 3
    stored = backup_env / "daily" / "backup-upload.tar.zst"
    assert stored.is_file()
    assert stored.with_name(stored.name + ".sha256").is_file()

    # Duplicate upload requires explicit overwrite confirmation.
    again = tmp_path / "_upload2.part"
    again.write_bytes(source.read_bytes())
    with pytest.raises(FileExistsError):
        transfer.store_upload(again, "backup-upload.tar.zst")
    again.write_bytes(source.read_bytes())
    assert transfer.store_upload(again, "backup-upload.tar.zst", confirm_overwrite=True)["name"] == "backup-upload.tar.zst"

    bad = tmp_path / "_bad.part"
    bad.write_bytes(b"not an archive")
    with pytest.raises(ValueError):
        transfer.store_upload(bad, "backup-bad.tar.zst")
    assert not (backup_env / "daily" / "backup-bad.tar.zst").exists()

    ticket = transfer.issue_download_ticket(stored)
    assert transfer.consume_download_ticket(ticket["ticket"]) == stored.resolve()
    assert transfer.consume_download_ticket(ticket["ticket"]) is None
    with pytest.raises(ValueError):
        transfer.store_upload(tmp_path / "x", "../escape.tar.zst")


# ---------------------------------------------------------------------------
# Runner validation, concurrency and cooldown
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def reset_runner():
    runner._jobs.clear()  # noqa: SLF001
    runner._order.clear()  # noqa: SLF001
    runner._active = None  # noqa: SLF001
    runner._last_started.clear()  # noqa: SLF001
    yield
    deadline = time.time() + 3
    while runner._active is not None and time.time() < deadline:  # noqa: SLF001
        time.sleep(0.01)
    runner._jobs.clear()  # noqa: SLF001
    runner._order.clear()  # noqa: SLF001
    runner._active = None  # noqa: SLF001
    runner._last_started.clear()  # noqa: SLF001


def _wait_terminal(job_id: str, timeout: float = 3.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = runner.get(job_id)
        if job and job["status"] in {"success", "failed", "timeout"}:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def test_runner_validation_and_platform_error(monkeypatch):
    job, status, error = runner.start("nope")
    assert job is None and status == 404 and "unknown" in error
    job, status, error = runner.start("backup", confirmed=False)
    assert job is None and status == 400
    job, status, error = runner.start("check-arch")
    assert status == 202 and error is None
    finished = _wait_terminal(job["id"])
    assert finished["status"] == "failed"
    assert "Linux" in finished["error"]
    assert any("Linux" in line for line in finished["output"])

    monkeypatch.setattr(runner, "maintenance_unavailable_reason", lambda: None)
    with pytest.raises(FileNotFoundError):
        # Sanity check: without the guard execution would fail on Windows.
        import subprocess

        subprocess.run(["definitely-not-an-executable"], check=False)


def test_runner_cooldown_and_concurrency(monkeypatch):
    monkeypatch.setattr(
        runner,
        "get_settings",
        lambda: SimpleNamespace(
            command_timeout_check=5,
            command_timeout_backup=5,
            action_cooldown_seconds=60,
        ),
    )
    first, status, _ = runner.start("check-arch")
    assert status == 202
    _wait_terminal(first["id"])
    again, status, error = runner.start("check-arch")
    assert again is None and status == 429 and "wait" in error

    release = threading.Event()
    started = threading.Event()

    def blocking(job, emit, timeout):  # noqa: ARG001
        started.set()
        release.wait(2)
        emit("done")
        return True, None

    job, status, error = runner.start_custom("restore", "Restore", "restore", blocking, 5)
    assert status == 202 and error is None
    assert started.wait(1)
    second, status, error = runner.start("check-docker")
    assert second is None and status == 409
    second_custom, status, error = runner.start_custom("restore", "Restore", "restore", blocking, 5)
    assert second_custom is None and status == 409
    release.set()
    finished = _wait_terminal(job["id"])
    assert finished["status"] == "success"
    assert finished["output"][-1] == "done"


def test_notification_manager_composes_console_channel():
    lines: list[str] = []
    manager_notify = NotificationManager([ConsoleNotificationProvider(lines.append)])
    result = manager_notify.broadcast(Notification("backup", "backup finished"))
    assert result == {"console": True}
    assert lines == ["[notify:backup] backup finished"]
