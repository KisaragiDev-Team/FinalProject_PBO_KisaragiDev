# Architecture

## Components

```text
Homelab Manager
├── hm                         # Arch lifecycle dispatcher
├── dev.ps1                    # Native Windows lifecycle
├── bin/homelab-manager        # Maintenance legacy CLI
├── scripts/                   # Notification-only maintenance engine
├── web/backend/app
│   ├── core/                  # Exceptions and cross-cutting support
│   ├── domain/                # Models and provider interfaces
│   ├── infrastructure/        # Providers and SQLite repositories
│   ├── services/              # Existing application business services
│   └── api/                   # HTTP routes
└── web/frontend               # React dashboard
```

## Request flow

```text
Browser
  -> React/Vite or static frontend
  -> FastAPI route
  -> service/application logic
  -> provider or repository
  -> OS, Docker, systemd, filesystem, or SQLite
  -> JSON response
```

API routes only translate HTTP. Services own application behavior. Providers isolate external platform dependencies. Repositories own structured persistence.

## Production flow

`./hm start` validates config, creates `.venv`, builds React, generates a dynamic systemd user unit, and starts it. Uvicorn serves the API and static frontend on one port. systemd owns restart and process lifecycle.

## Development flow

`dev.ps1 start` starts FastAPI and Vite separately on Windows. `HM_WEB_PROVIDER_MODE=mock` explicitly enables mock Docker and service-manager providers. Mock mode must never be silently enabled in production.

## Persistence flow

SQLite stores metrics and may store future structured metadata. Backup archives remain files and keep SHA-256 sidecars. Restore staging and runtime files are separate from source and build directories.

## Platform abstraction

The system provider abstracts Linux vs Windows metrics. Container provider separates real Docker from mock Docker. Service manager provider separates systemd from mock status. Notification provider is abstracted for Telegram/console channels.
