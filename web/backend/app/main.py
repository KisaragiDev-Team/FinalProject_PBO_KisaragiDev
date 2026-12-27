"""FastAPI application: JSON API + static frontend."""

from __future__ import annotations

import pathlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from . import __version__
from .api import actions, backups, health, logs, scheduler, settings as settings_api, system, updates
from .config import DATA_DIR, RESTORE_DIR, WEB_LOG_DIR, get_settings
from .core.exceptions import (
    AuthorizationError,
    BackupError,
    ConfigurationError,
    HomelabManagerError,
    PersistenceError,
    ProviderUnavailableError,
    ResourceNotFoundError,
    RestoreError,
    SchedulerError,
)
from .services import metrics

settings = get_settings()
store = metrics.MetricsStore(
    path=DATA_DIR / "metrics.sqlite",
    interval=settings.metrics_interval,
    retention_days=settings.metrics_retention_days,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    WEB_LOG_DIR.mkdir(parents=True, exist_ok=True)
    RESTORE_DIR.mkdir(parents=True, exist_ok=True)
    for directory in (DATA_DIR, WEB_LOG_DIR, RESTORE_DIR):
        try:
            directory.chmod(0o700)
        except OSError:
            pass
    store.start()
    system.bind_store(store)
    try:
        yield
    finally:
        store.stop()


app = FastAPI(
    title="Homelab Manager Dashboard",
    version=__version__,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


_EXCEPTION_STATUS: tuple[tuple[type[HomelabManagerError], int], ...] = (
    (ResourceNotFoundError, 404),
    (AuthorizationError, 403),
    (ConfigurationError, 503),
    (ProviderUnavailableError, 503),
    (SchedulerError, 503),
    (PersistenceError, 500),
    (BackupError, 500),
    (RestoreError, 500),
)


def _register_exception_handlers(application: FastAPI) -> None:
    for error_type, status_code in _EXCEPTION_STATUS:
        application.add_exception_handler(
            error_type,
            lambda request, exc, code=status_code: JSONResponse(
                {"detail": str(exc) or type(exc).__name__}, status_code=code
            ),
        )


_register_exception_handlers(app)


@app.middleware("http")
async def access_guard(request: Request, call_next):
    path = request.url.path
    # The download endpoint authenticates with a short-lived single-use ticket
    # carried in the URL, because a browser navigation cannot set an
    # Authorization header.  The ticket is validated (and consumed) by the route.
    ticket_download = path == "/api/backups/download"
    if (
        settings.auth_enabled
        and path.startswith("/api")
        and path != "/api/health"
        and not ticket_download
    ):
        header = request.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if not token:
            token = request.headers.get("x-auth-token", "").strip()
        if token != settings.auth_token:
            return JSONResponse({"detail": "unauthorized"}, status_code=401)

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'",
    )
    return response


for module in (health, system, updates, backups, logs, scheduler, settings_api, actions):
    app.include_router(module.router)


@app.get("/api", include_in_schema=False)
def api_root() -> dict:
    return {"name": "homelab-manager-dashboard", "version": __version__, "docs": None}


def _safe_file(base: pathlib.Path, relative: str) -> pathlib.Path | None:
    try:
        candidate = (base / relative).resolve()
    except OSError:
        return None
    if base.resolve() not in candidate.parents and candidate != base.resolve():
        return None
    return candidate if candidate.is_file() else None


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str):
    if full_path.startswith("api/") or full_path == "api":
        return JSONResponse({"detail": "not found"}, status_code=404)

    dist = settings.frontend_dist
    if not dist.is_dir():
        return PlainTextResponse(
            "Frontend build not found. Run `npm run build` in web/frontend "
            "(output is expected in web/frontend/dist).",
            status_code=503,
        )

    if full_path:
        candidate = _safe_file(dist, full_path)
        if candidate:
            return FileResponse(candidate)

    index = dist / "index.html"
    if index.is_file():
        # SPA shell must never be cached: a stale index.html would reference
        # old hashed assets and render a blank page after a rebuild.
        return FileResponse(index, media_type="text/html", headers={"Cache-Control": "no-cache"})
    return PlainTextResponse("index.html missing from frontend build", status_code=503)
