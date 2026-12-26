"""Service-manager providers (systemd user and explicit mock)."""

from __future__ import annotations

from typing import Sequence

from ...core.exceptions import ProviderUnavailableError
from ...domain.interfaces import BaseServiceManagerProvider
from ...services import commands


class SystemdServiceProvider(BaseServiceManagerProvider):
    """Read and control systemd *user* units; never requires root."""

    def _run(self, args: list[str], timeout: float = 15) -> dict:
        result = commands.run(["systemctl", "--user", *args], timeout=timeout)
        return result

    def status(self, unit: str) -> dict:
        props = self.show(unit, ["ActiveState", "UnitFileState", "SubState"])
        return {
            "available": bool(props),
            "mode": "real",
            "unit": unit,
            "ActiveState": props.get("ActiveState", "unknown"),
            "UnitFileState": props.get("UnitFileState", "unknown"),
            "SubState": props.get("SubState", "unknown"),
        }

    def show(self, unit: str, properties: Sequence[str]) -> dict[str, str]:
        result = self._run(
            [
                "show",
                unit,
                "--timestamp=unix",
                *[f"--property={prop}" for prop in properties],
            ]
        )
        data: dict[str, str] = {}
        if result["ok"]:
            for line in result["stdout"].splitlines():
                key, _, value = line.partition("=")
                if key:
                    data[key] = value
        return data

    def enable(self, unit: str) -> None:
        result = self._run(["enable", unit])
        if not result["ok"]:
            raise ProviderUnavailableError("could not enable systemd user unit")

    def disable(self, unit: str) -> None:
        result = self._run(["disable", unit])
        if not result["ok"]:
            raise ProviderUnavailableError("could not disable systemd user unit")

    def daemon_reload(self) -> None:
        result = self._run(["daemon-reload"], timeout=15)
        if not result["ok"]:
            raise ProviderUnavailableError("systemctl --user daemon-reload failed")

    def restart(self, unit: str) -> None:
        result = self._run(["restart", unit], timeout=20)
        if not result["ok"]:
            raise ProviderUnavailableError("could not restart systemd user unit")

    def set_enabled_now(self, unit: str, enabled: bool) -> None:
        action = "enable" if enabled else "disable"
        result = self._run([action, "--now", unit], timeout=25)
        if not result["ok"]:
            raise ProviderUnavailableError(f"could not {action} {unit}")


class MockServiceProvider(BaseServiceManagerProvider):
    """In-memory service state for Windows development and tests."""

    def __init__(self, active: bool = True, enabled: bool = True) -> None:
        self._active = active
        self._enabled = enabled

    def status(self, unit: str) -> dict:
        return {
            "available": True,
            "mode": "mock",
            "unit": unit,
            "ActiveState": "active" if self._active else "inactive",
            "UnitFileState": "enabled" if self._enabled else "disabled",
            "SubState": "running" if self._active else "dead",
        }

    def show(self, unit: str, properties: Sequence[str]) -> dict[str, str]:
        full = {
            "Id": unit,
            "ActiveState": "active" if self._active else "inactive",
            "SubState": "running" if self._active else "dead",
            "UnitFileState": "enabled" if self._enabled else "disabled",
            "Result": "success",
            "ExecMainStatus": "0",
        }
        return {prop: full.get(prop, "") for prop in properties}

    def enable(self, unit: str) -> None:
        self._enabled = True

    def disable(self, unit: str) -> None:
        self._enabled = False

    def daemon_reload(self) -> None:
        return None

    def restart(self, unit: str) -> None:
        self._active = True

    def set_enabled_now(self, unit: str, enabled: bool) -> None:
        self._enabled = enabled
        self._active = enabled
