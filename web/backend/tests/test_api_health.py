import os

from fastapi.testclient import TestClient


def test_health_exposes_explicit_mock_provider(monkeypatch):
    monkeypatch.setenv("HM_WEB_PROVIDER_MODE", "mock")
    os.environ.setdefault("HM_WEB_METRICS_INTERVAL", "30")
    from app.main import app

    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["provider_mode"] == "mock"
    assert payload["container_provider"]["mode"] == "mock"
