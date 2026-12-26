"""GET /api/health"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter

from .. import __version__
from ..config import STATE_FILE, get_settings
from ..core.exceptions import HomelabManagerError
from ..infrastructure.providers import factory
from ..services.monitoring import get_monitoring_service

router = APIRouter(tags=["health"])
_STARTED = time.monotonic()


@router.get("/api/health")
def health() -> dict:
    settings = get_settings()
    monitoring = get_monitoring_service()
    try:
        server_overview = monitoring.server_overview()
    except HomelabManagerError as exc:
        server_overview = {"error": str(exc)}

    return {
        "status": "ok",
        "version": __version__,
        "time": datetime.now(timezone.utc).isoformat(),
        "app_uptime_seconds": round(time.monotonic() - _STARTED, 1),
        "state_file": STATE_FILE.is_file(),
        "frontend_built": (settings.frontend_dist / "index.html").is_file(),
        "auth_enabled": settings.auth_enabled,
        "mode": "dashboard",
        "provider_mode": factory.provider_mode(),
        "system_provider_mode": monitoring.system_provider.mode,
        "container_provider": monitoring.container_health(),
        "server": server_overview,
    }
