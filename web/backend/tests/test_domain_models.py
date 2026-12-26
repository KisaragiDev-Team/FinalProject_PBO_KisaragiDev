"""Domain model invariants and state transitions."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.domain.models import (
    BackupArchive,
    BackupJob,
    HealthStatus,
    Incident,
    JobStatus,
    Notification,
    Server,
    ServiceStatus,
    Severity,
    SystemMetrics,
    UpdateCheckResult,
)


def test_system_metrics_validation_and_percentages():
    metrics = SystemMetrics(
        cpu_percent=25.5,
        memory_used_bytes=4 * 1024**3,
        memory_total_bytes=16 * 1024**3,
        disk_used_bytes=50,
        disk_total_bytes=200,
        uptime_seconds=100,
    )
    assert metrics.memory_percent == 25.0
    assert metrics.disk_percent == 25.0
    assert metrics.is_collectable

    with pytest.raises(ValueError):
        SystemMetrics(101, 1, 2, 1, 2, 1)
    with pytest.raises(ValueError):
        SystemMetrics(10, 3, 2, 1, 2, 1)
    with pytest.raises(ValueError):
        SystemMetrics(10, 1, 2, 1, 2, -1)


def test_system_metrics_without_cpu_is_not_collectable():
    metrics = SystemMetrics(None, 1, 2, 1, 2, 1)
    assert not metrics.is_collectable
    assert metrics.memory_percent == 50.0


def test_server_aggregate_is_encapsulated_and_validates_services():
    server = Server(" arch ", "linux")
    assert server.name == "arch"
    assert server.overall_status is HealthStatus.UNAVAILABLE

    server.add_service(ServiceStatus("web", HealthStatus.OK, True))
    assert server.overall_status is HealthStatus.OK
    with pytest.raises(ValueError):
        server.add_service(ServiceStatus("web", HealthStatus.OK, True))

    server.add_service(ServiceStatus("docker", HealthStatus.UNAVAILABLE, False, "not running"))
    assert server.overall_status is HealthStatus.DEGRADED
    assert server.service("docker").detail == "not running"
    assert isinstance(server.services, tuple)
    with pytest.raises(AttributeError):
        server.services.append(ServiceStatus("x", HealthStatus.OK, True))  # type: ignore[attr-defined]

    payload = server.to_dict()
    assert payload["overall_status"] == "degraded"
    assert len(payload["services"]) == 2


def test_service_status_type_validation():
    with pytest.raises(ValueError):
        ServiceStatus("", HealthStatus.OK, True)
    with pytest.raises(TypeError):
        ServiceStatus("web", "ok", True)  # type: ignore[arg-type]


def test_backup_job_guarded_transitions():
    job = BackupJob("abc123", "restore")
    assert job.status is JobStatus.QUEUED
    assert not job.is_terminal
    with pytest.raises(ValueError):
        job.finish()
    job.start()
    assert job.status is JobStatus.RUNNING
    assert job.started_at is not None
    with pytest.raises(ValueError):
        job.start()
    job.finish(ok=True)
    assert job.status is JobStatus.SUCCESS
    assert job.is_terminal
    assert job.error is None
    assert job.finished_at is not None

    failed = BackupJob("def456", "backup")
    failed.start()
    failed.finish(ok=False, error="disk full")
    assert failed.status is JobStatus.FAILED
    assert failed.error == "disk full"

    timed_out = BackupJob("ghi789", "backup")
    timed_out.start()
    timed_out.finish(ok=True, timed_out=True)
    assert timed_out.status is JobStatus.TIMEOUT
    assert timed_out.error == "job failed"


def test_update_check_result_is_immutable_and_detects_updates():
    result = UpdateCheckResult(
        kind="arch",
        status=HealthStatus.OK,
        update_count=2,
        details={"official_count": 2},
    )
    assert result.has_updates
    with pytest.raises(TypeError):
        result.details["x"] = 1  # type: ignore[index]
    with pytest.raises(ValueError):
        UpdateCheckResult("arch", HealthStatus.OK, -1)
    assert not UpdateCheckResult("arch", HealthStatus.UNAVAILABLE, 0).has_updates


def test_incident_from_check_result():
    ok = UpdateCheckResult("arch", HealthStatus.OK, 1)
    assert Incident.from_check_result("arch", ok) is None

    failed = UpdateCheckResult("docker", HealthStatus.DEGRADED, 0, {"error": "partial"})
    incident = Incident.from_check_result("docker", failed)
    assert incident is not None
    assert incident.severity is Severity.WARNING
    assert incident.detail == "partial"
    assert not incident.resolved
    resolved = incident.resolve()
    assert resolved.resolved and resolved.source == "docker"

    unavailable = UpdateCheckResult("arch", HealthStatus.UNAVAILABLE, 0)
    critical = Incident.from_check_result("arch", unavailable)
    assert critical is not None and critical.severity is Severity.CRITICAL
    with pytest.raises(ValueError):
        Incident("", "title", Severity.INFO)


def test_notification_mark_sent_and_validation():
    now = datetime.now(timezone.utc)
    note = Notification("update", "2 updates available", now)
    sent = note.mark_sent()
    assert note.sent is False and sent.sent is True
    with pytest.raises(ValueError):
        Notification("", "message")
    with pytest.raises(ValueError):
        Notification("key", "   ")


def test_backup_archive_sidecar_status():
    archive = BackupArchive("backup-1.tar.zst", "weekly", 10, "missing_sidecar", "now")
    assert not archive.is_verified
    with pytest.raises(ValueError):
        BackupArchive("backup-1.tar.zst", "weekly", 10, "weird")
