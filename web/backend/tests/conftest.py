"""Shared test bootstrap: native path and isolated runtime data.

Tests must never touch the developer's real runtime data or configuration.
The environment is prepared before ``app`` modules are imported so
``app.config`` resolves paths inside a throw-away directory.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import sys
import tempfile

BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_RUNTIME = pathlib.Path(tempfile.mkdtemp(prefix="homelab-manager-tests-"))
os.environ["HM_WEB_RUNTIME_DIR"] = str(_RUNTIME)
os.environ["HM_MANAGER_RUNTIME_DIR"] = str(_RUNTIME)
os.environ.setdefault("HM_WEB_PROVIDER_MODE", "mock")
os.environ.setdefault("HM_WEB_METRICS_INTERVAL", "3600")
os.environ.setdefault("HM_WEB_ACTION_COOLDOWN", "0")
os.environ.setdefault("HM_WEB_AUTH_TOKEN", "")
os.environ.setdefault("HM_WEB_BACKUP_ROOTS", str(_RUNTIME / "backups"))
os.environ.setdefault("HM_WEB_LOG_DIR", str(_RUNTIME / "logs"))
os.environ.setdefault("HM_WEB_RESTORE_ROOT_PREFIX", str(_RUNTIME / "restore-root"))


def pytest_sessionfinish(session, exitstatus) -> None:  # noqa: ARG001
    shutil.rmtree(_RUNTIME, ignore_errors=True)
