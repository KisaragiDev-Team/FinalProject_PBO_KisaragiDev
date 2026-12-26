"""FastAPI endpoint smoke and contract tests (native Windows, mock mode)."""

from __future__ import annotations

import dataclasses
import io
import pathlib
import time

import pytest
import zstandard
import tarfile
import json

from fastapi.testclient import TestClient

import app.main as main
from app.infrastructure.providers.scheduler import MockSchedulerProvider
from app.services import backups, runner


@pytest.fixture()
def client():
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean_runner_scheduler():
    MockSchedulerProvider.reset()
    runner._jobs.clear()  # noqa: SLF001
    runner._order.clear()  # noqa: SLF001
    runner._active = None  # noqa: SLF001
    runner._last_started.clear()  # noqa: SLF001
    yield
    deadline = time.time() + 2
    while runner._active is not None and time.time() < deadline:  # noqa: SLF001
        time.sleep(0.01)
    runner._jobs.clear()  # noqa: SLF001
    runner._order.clear()  # noqa: SLF001
    runner._active = None  # noqa: SLF001
    runner._last_started.clear()  # noqa: SLF001
    MockSchedulerProvider.reset()


def test_health_reports_provider_modes_and_server_overview(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["provider_mode"] == "mock"
    assert payload["system_provider_mode"] == "mock"
    assert payload["container_provider"]["mode"] == "mock"
    assert payload["container_provider"]["available"] is True
    assert payload["server"]["name"] == "mock-arch"
    assert payload["server"]["overall_status"] == "ok"
    assert {item["name"] for item in payload["server"]["services"]} == {
        "homelab-manager-web.service",
        "docker",
    }
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_system_endpoints(client):
    system = client.get("/api/system")
    assert system.status_code == 200
    data = system.json()
    assert data["hostname"] == "mock-arch"
    assert data["provider_mode"] == "mock"
    assert data["system_provider_mode"] == "mock"
    assert data["memory"]["total"] > 0

    history = client.get("/api/system/history", params={"range": "1h"})
    assert history.status_code == 200
    payload = history.json()
    assert payload["range"] == "1h"
    assert isinstance(payload["points"], list)

    invalid = client.get("/api/system/history", params={"range": "7d"})
    assert invalid.status_code == 422


def test_updates_settings_logs(client, monkeypatch):
    updates = client.get("/api/updates")
    assert updates.status_code == 200
    assert {"arch", "docker", "incidents", "state_error"} <= set(updates.json())

    settings = client.get("/api/settings")
    assert settings.status_code == 200
    settings_payload = settings.json()
    assert settings_payload["read_only"] is True
    assert "poll_ms" in settings_payload["web"]

    logs = client.get("/api/logs")
    assert logs.status_code == 200


def test_scheduler_api_mock_flow(client):
    snapshot = client.get("/api/scheduler")
    assert snapshot.status_code == 200
    payload = snapshot.json()
    assert payload["provider_mode"] == "mock"
    assert [timer["key"] for timer in payload["timers"]] == [
        "arch",
        "docker",
        "backup",
        "report",
    ]

    preview = client.post(
        "/api/scheduler/arch/preview",
        json={"frequency": "daily", "time": "04:20"},
    )
    assert preview.status_code == 200
    assert preview.json()["proposed"]["calendar"].startswith("*-*-* 04:20:00")

    bad = client.post(
        "/api/scheduler/arch/preview",
        json={"frequency": "weekly", "time": "25:00", "weekday": "monday"},
    )
    assert bad.status_code == 400

    unconfirmed = client.post(
        "/api/scheduler/arch/schedule",
        json={"frequency": "daily", "time": "04:20", "confirm": False},
    )
    assert unconfirmed.status_code == 400

    applied = client.post(
        "/api/scheduler/arch/schedule",
        json={"frequency": "daily", "time": "04:20", "confirm": True},
    )
    assert applied.status_code == 200
    assert applied.json()["calendar"].startswith("*-*-* 04:20:00")

    toggled = client.post(
        "/api/scheduler/arch/toggle",
        json={"enabled": False, "confirm": True},
    )
    assert toggled.status_code == 200
    assert toggled.json()["active"] is False

    unknown = client.post(
        "/api/scheduler/evil/preview",
        json={"frequency": "daily", "time": "04:20"},
    )
    assert unknown.status_code == 400


def test_runner_actions_api_reports_platform_limitation(client):
    unconfirmed = client.post("/api/actions/backup", json={"confirm": False})
    assert unconfirmed.status_code == 400

    started = client.post("/api/actions/check-arch")
    assert started.status_code == 202
    job_id = started.json()["job"]["id"]

    deadline = time.time() + 3
    job = None
    while time.time() < deadline:
        response = client.get(f"/api/actions/{job_id}")
        assert response.status_code == 200
        job = response.json()
        if job["status"] in {"success", "failed", "timeout"}:
            break
        time.sleep(0.02)
    assert job is not None and job["status"] == "failed"
    assert "Linux" in task_error(job)

    listing = client.get("/api/actions")
    assert listing.status_code == 200
    assert any(item["id"] == job_id for item in listing.json()["jobs"])
    assert client.get("/api/actions/doesnotexist").status_code == 404


def task_error(job: dict) -> str:
    return str(job.get("error") or "") + "\n" + "\n".join(job.get("output") or [])


def _upload_archive_bytes() -> bytes:
    manifest = {
        "created_at": "2026-12-26T00:00:00+00:00",
        "hostname": "arch",
        "compose_files": ["/home/server/proj/docker-compose.yml"],
    }
    files = {
        "MANIFEST.json": json.dumps(manifest).encode("utf-8"),
        "compose/proj/docker-compose.yml": b"services: {}\n",
    }
    buffer = io.BytesIO()
    compressor = zstandard.ZstdCompressor()
    with compressor.stream_writer(buffer, closefd=False) as writer:
        with tarfile.open(fileobj=writer, mode="w|") as archive:
            for name, payload in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def test_backups_api_upload_snapshot_ticket_download_and_delete(client):
    empty = client.get("/api/backups")
    assert empty.status_code == 200
    assert empty.json()["counts"]["total"] == 0

    storage = client.get("/api/backups/storage")
    assert storage.status_code == 200
    assert storage.json()["upload_max_mb"] >= 1

    archive_bytes = _upload_archive_bytes()
    upload = client.post(
        "/api/backups/upload",
        params={"filename": "backup-api-test.tar.zst"},
        content=archive_bytes,
    )
    assert upload.status_code == 201, upload.text
    uploaded = upload.json()
    assert uploaded["name"] == "backup-api-test.tar.zst"
    assert uploaded["archive"]["entries"] == 2

    snapshot = client.get("/api/backups").json()
    assert snapshot["counts"]["total"] == 1
    item = snapshot["history"][0]
    assert item["name"] == "backup-api-test.tar.zst"
    assert item["sha256"]["status"] == "verified"

    ticket_response = client.post(
        "/api/backups/daily/backup-api-test.tar.zst/download-ticket"
    )
    assert ticket_response.status_code == 200
    ticket = ticket_response.json()["ticket"]
    download = client.get("/api/backups/download", params={"ticket": ticket})
    assert download.status_code == 200
    assert download.content == archive_bytes
    # Tickets are single-use.
    assert client.get("/api/backups/download", params={"ticket": ticket}).status_code == 404

    preview = client.post(
        "/api/backups/restore/preview",
        json={"kind": "daily", "name": "backup-api-test.tar.zst"},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["archive"]["entries"] == 2

    unconfirmed = client.post(
        "/api/backups/delete",
        json={
            "kind": "daily",
            "name": "backup-api-test.tar.zst",
            "confirm_name": "backup-api-test.tar.zst",
            "confirm_size": len(archive_bytes),
            "confirm": False,
        },
    )
    assert unconfirmed.status_code == 400
    deleted = client.post(
        "/api/backups/delete",
        json={
            "kind": "daily",
            "name": "backup-api-test.tar.zst",
            "confirm_name": "backup-api-test.tar.zst",
            "confirm_size": len(archive_bytes),
            "confirm": True,
        },
    )
    assert deleted.status_code == 200
    assert client.get("/api/backups").json()["counts"]["total"] == 0


def test_upload_rejects_invalid_name_and_content(client):
    bad_name = client.post(
        "/api/backups/upload",
        params={"filename": "evil.sh"},
        content=b"x",
    )
    assert bad_name.status_code == 400
    bad_content = client.post(
        "/api/backups/upload",
        params={"filename": "backup-bad.tar.zst"},
        content=b"not zstd",
    )
    assert bad_content.status_code == 400


def test_retention_and_storage_validation(client):
    unconfirmed = client.post(
        "/api/backups/retention",
        json={"keep_daily": 3, "keep_weekly": 2, "confirm": False},
    )
    assert unconfirmed.status_code == 400

    forbidden = client.post(
        "/api/backups/storage",
        json={"root": str(pathlib.Path("C:/Windows")), "confirm": True},
    )
    assert forbidden.status_code == 400

    bad_day = client.post(
        "/api/backups/retention",
        json={"keep_daily": 3, "keep_weekly": 2, "weekly_day": "funday", "confirm": True},
    )
    assert bad_day.status_code == 400


def test_invalid_provider_mode_returns_503_via_exception_handler(client, monkeypatch):
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "bogus")
    response = client.get("/api/health")
    assert response.status_code == 503
    assert "HM_WEB_PROVIDER_MODE" in response.json()["detail"]


def test_auth_guard_when_token_enabled(client, monkeypatch):
    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, auth_token="secret-token"))
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/system").status_code == 401
    assert client.get("/api/system", headers={"Authorization": "Bearer wrong"}).status_code == 401
    authorized = client.get("/api/system", headers={"Authorization": "Bearer secret-token"})
    assert authorized.status_code == 200
    assert client.get("/api/system", headers={"X-Auth-Token": "secret-token"}).status_code == 200
