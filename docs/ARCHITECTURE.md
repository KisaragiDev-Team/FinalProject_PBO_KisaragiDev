# Architecture

## Components

```text
Homelab Manager
├── hm                         # Arch Linux lifecycle (./hm start, stop, status)
├── dev.ps1                    # Native Windows lifecycle (setup/start/stop/test/build/status)
├── bin/homelab-manager        # Legacy maintenance dispatcher (bash)
├── scripts/                   # Notification-only maintenance engine (unchanged behaviour)
└── web/backend/app
    ├── config.py              # Runtime/config path resolution (XDG runtime + legacy fallback)
    ├── core/                  # Exceptions, compression helper (zstd)
    ├── domain/                # Models and ABC provider interfaces
    ├── infrastructure/
    │   ├── providers/         # System, package, container, service, scheduler, notification
    │   └── database/          # SQLite MetricsRepository
    ├── services/              # Application services (monitoring, metrics, backups, restore, ...)
    └── api/                   # HTTP routes
```

## Request flow

```text
Browser
  -> React/Vite dev server or static frontend served by FastAPI
  -> FastAPI route (api/)
  -> application service (services/)
  -> provider interface or repository (domain/interfaces.py)
  -> OS, Docker, systemd, filesystem, Telegram, or SQLite
  -> JSON response
```

API routes translate HTTP. Services own application behaviour, validate input
and compose providers/repositories through their constructors. Providers
isolate platform integration. `MetricsRepository` owns SQL persistence.
Domain exceptions from `core/exceptions.py` are mapped to JSON responses in
`main.py` (for example `ConfigurationError` -> 503).

## Provider selection

`infrastructure/providers/factory.py` selects concrete providers:

| Area | Interface | Real implementation | Explicit mock |
|---|---|---|---|
| Host/metrics | `BaseSystemProvider` | `ArchSystemProvider`, `WindowsSystemProvider` | `MockSystemProvider` |
| Packages | `BasePackageManagerProvider` | `ArchPacmanProvider`, `WindowsPackageManagerProvider` (unsupported) | `MockPackageManagerProvider` |
| Containers | `BaseContainerProvider` | `RealDockerProvider` | `MockDockerProvider` |
| Services | `BaseServiceManagerProvider` | `SystemdServiceProvider` | `MockServiceProvider` |
| Scheduler | `BaseSchedulerProvider` | `SystemdSchedulerProvider` | `MockSchedulerProvider` |
| Notifications | `BaseNotificationProvider` | `TelegramNotificationProvider`, `ConsoleNotificationProvider` | console/fake channel |

`HM_WEB_PROVIDER_MODE` accepts `auto`, `real`, or `mock` (invalid values raise
`ConfigurationError`). Unix defaults to `auto`; Windows defaults to `mock`.
`/api/health` always exposes `provider_mode`, `system_provider_mode`, container
health and a `server` overview so the selected mode is visible.

## Production flow (Arch Linux)

`./hm start` prepares configuration only when missing, creates the root
`.venv` with a requirements fingerprint, builds the frontend when `dist` is
missing or older than sources, renders a systemd user unit for the actual
repository/runtime paths, attempts to enable linger and starts the unit once
(no duplicate instance if already active). Uvicorn serves API and static
frontend on one port. `./hm stop` stops the unit and keeps all data.

Default runtime directory: `${XDG_DATA_HOME:-$HOME/.local/share}/homelab-manager`
(overridable via `HM_WEB_RUNTIME_DIR`). It holds state, logs, backups, metrics
SQLite, audit log and restore staging. Legacy in-repo data (`state/`, `logs/`,
`backups/`, `web/data/`) is still preferred when it already exists and the
runtime copy does not, so existing installations keep their history.

## Development flow (native Windows)

`dev.ps1 start` sets `HM_WEB_PROVIDER_MODE=mock`, runtime directory `var/`, and
starts FastAPI (`http://127.0.0.1:8090`) and Vite (`http://127.0.0.1:5173`)
once each with PID files under `var/run`. `dev.ps1 stop` kills process trees.
No WSL, Docker Desktop, or Linux VM is required. Mock mode is explicit and
cannot be enabled silently in production (`auto` on Linux never falls back to
mock).

## Platform abstraction details

- The system provider abstracts Linux `/proc`/`/sys` metrics from native
  Windows Win32/ctypes metrics and mock data.
- The container provider separates real Docker CLI queries from mock data;
  unavailable Docker raises `ProviderUnavailableError`, which health handling
  converts into `available: false`.
- The service manager provider separates systemd user units from mock status.
- Timer/schedule editing uses a scheduler provider (systemd drop-ins or shared
  in-memory mock state), while schedule validation stays in the service.
- Maintenance actions (`runner.py`) refuse clearly in native Windows or mock
  mode instead of failing with a missing bash executable.
- Zstandard archive reading uses stdlib `compression.zstd` when available and
  falls back to the `zstandard` package on Python 3.11/3.12.

## Persistence flow

SQLite (`metrics.sqlite` under the runtime data directory) stores metrics
samples through `MetricsRepository`. Backup archives remain files with SHA-256
sidecars. Backup/restore validation uses `tarfile` + zstd streaming, rejects
absolute paths, traversal, links, device/fifo entries and oversized archives,
and routes restore destinations through `restore_root_prefix`.

`NotificationManager` broadcasts `Notification` objects to notification channel
providers with per-channel error isolation. It is exercised by tests; the
existing maintenance scripts continue to own scheduled Telegram delivery, and
the dashboard does not yet trigger automatic notifications for every action.
