"""Scheduler providers: systemd user timers on Arch, in-memory mock on dev."""

from __future__ import annotations

import os
import threading
import time
from typing import Sequence

from ...config import SYSTEMD_USER_DIR
from ...core.exceptions import SchedulerError
from ...domain.interfaces import BaseSchedulerProvider
from ...services import commands

DROPIN_NAME = "50-dashboard.conf"


class SystemdSchedulerProvider(BaseSchedulerProvider):
    """Read and update drop-ins for the allow-listed Homelab Manager timers."""

    _write_lock = threading.Lock()

    @property
    def mode(self) -> str:
        return "real"

    def show_unit(self, unit: str, properties: Sequence[str]) -> dict[str, str]:
        result = commands.run(
            [
                "systemctl",
                "--user",
                "show",
                unit,
                "--timestamp=unix",
                *[f"--property={prop}" for prop in properties],
            ],
            timeout=8,
        )
        data: dict[str, str] = {}
        if result["ok"]:
            for line in result["stdout"].splitlines():
                key, _, value = line.partition("=")
                if key:
                    data[key] = value
        return data

    def dropin_path(self, unit: str) -> str:
        return str(SYSTEMD_USER_DIR / f"{unit}.d" / DROPIN_NAME)

    def has_dropin(self, unit: str) -> bool:
        return (SYSTEMD_USER_DIR / f"{unit}.d" / DROPIN_NAME).is_file()

    def write_dropin(self, unit: str, content: str) -> str:
        path = SYSTEMD_USER_DIR / f"{unit}.d" / DROPIN_NAME
        with self._write_lock:
            try:
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                tmp = path.with_suffix(".conf.tmp")
                tmp.write_text(content, encoding="utf-8")
                os.chmod(tmp, 0o644)
                os.replace(tmp, path)
            except OSError as exc:
                raise SchedulerError(f"tidak dapat menulis drop-in timer: {exc}") from exc
        return str(path)

    def daemon_reload(self) -> None:
        result = commands.run(["systemctl", "--user", "daemon-reload"], timeout=15)
        if not result["ok"]:
            raise SchedulerError(
                "daemon-reload gagal: " + (result["stderr"] or "").strip()[:200]
            )

    def restart(self, unit: str) -> None:
        result = commands.run(["systemctl", "--user", "restart", unit], timeout=20)
        if not result["ok"]:
            raise SchedulerError(
                "restart timer gagal: " + (result["stderr"] or "").strip()[:200]
            )

    def set_enabled_now(self, unit: str, enabled: bool) -> None:
        action = "enable" if enabled else "disable"
        result = commands.run(
            ["systemctl", "--user", action, "--now", unit], timeout=25
        )
        if not result["ok"]:
            raise SchedulerError(
                f"gagal {action} {unit}: "
                + (result["stderr"] or result["stdout"] or "").strip()[:200]
            )


class MockSchedulerProvider(BaseSchedulerProvider):
    """In-memory timer provider used when mock mode is explicitly enabled."""

    # Shared across instances so edits made through one API request are visible
    # on the next status request (the factory creates a provider per call).
    _dropins: dict[str, str] = {}
    _calendars: dict[str, str] = {
        "homelab-manager-arch.timer": "*-*-* 06:00:00 Asia/Jakarta",
        "homelab-manager-docker.timer": "*-*-* 06:30:00 Asia/Jakarta",
        "homelab-manager-backup.timer": "*-*-* 02:30:00 Asia/Jakarta",
        "homelab-manager-report.timer": "Mon *-*-* 07:00:00 Asia/Jakarta",
    }
    _enabled: dict[str, bool] = {}
    _descriptions: dict[str, str] = {
        "homelab-manager-arch.timer": "Homelab Manager - Arch update check",
        "homelab-manager-docker.timer": "Homelab Manager - Docker update check",
        "homelab-manager-backup.timer": "Homelab Manager - daily backup",
        "homelab-manager-report.timer": "Homelab Manager - weekly report",
    }

    @classmethod
    def reset(cls) -> None:
        cls._dropins.clear()
        cls._enabled.clear()
        cls._calendars = {
            "homelab-manager-arch.timer": "*-*-* 06:00:00 Asia/Jakarta",
            "homelab-manager-docker.timer": "*-*-* 06:30:00 Asia/Jakarta",
            "homelab-manager-backup.timer": "*-*-* 02:30:00 Asia/Jakarta",
            "homelab-manager-report.timer": "Mon *-*-* 07:00:00 Asia/Jakarta",
        }

    @property
    def mode(self) -> str:
        return "mock"

    def show_unit(self, unit: str, properties: Sequence[str]) -> dict[str, str]:
        now = int(time.time())
        is_timer = unit.endswith(".timer")
        if is_timer:
            enabled = self._enabled.get(unit, True)
            calendar = self._calendars.get(unit, "")
            full = {
                "Id": unit,
                "Description": self._descriptions.get(unit, f"Mock {unit}"),
                "ActiveState": "active" if enabled else "inactive",
                "SubState": "waiting" if enabled else "dead",
                "UnitFileState": "enabled" if enabled else "disabled",
                "NextElapseUSecRealtime": f"@{now + 3600}" if enabled else "",
                "LastTriggerUSec": f"@{now - 3600}" if enabled else "",
                "TimersCalendar": f"{{ OnCalendar={calendar}; next_elapse=... }}" if calendar else "",
                "Persistent": "yes",
                "DropInPaths": str(self.dropin_path(unit)) if self.has_dropin(unit) else "",
            }
        else:
            full = {
                "Id": unit,
                "Description": f"Mock {unit}",
                "ActiveState": "inactive",
                "SubState": "dead",
                "UnitFileState": "static",
                "Result": "success",
                "ExecMainStatus": "0",
                "ExecMainExitTimestamp": str(now - 86400),
            }
        return {prop: full.get(prop, "") for prop in properties}

    def dropin_path(self, unit: str) -> str:
        return str(SYSTEMD_USER_DIR / f"{unit}.d" / DROPIN_NAME)

    def has_dropin(self, unit: str) -> bool:
        return unit in self._dropins

    def write_dropin(self, unit: str, content: str) -> str:
        self._dropins[unit] = content
        calendar = ""
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("OnCalendar=") and stripped != "OnCalendar=":
                calendar = stripped.split("=", 1)[1].strip()
        if calendar:
            self._calendars[unit] = calendar
        return self.dropin_path(unit)

    def daemon_reload(self) -> None:
        return None

    def restart(self, unit: str) -> None:
        return None

    def set_enabled_now(self, unit: str, enabled: bool) -> None:
        self._enabled[unit] = enabled
