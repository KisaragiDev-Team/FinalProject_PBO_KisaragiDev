"""Service-manager providers."""

from __future__ import annotations

import shutil
import subprocess

from ...core.exceptions import ProviderUnavailableError
from ...domain.interfaces import BaseServiceManagerProvider


class SystemdServiceProvider(BaseServiceManagerProvider):
    def _run(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        executable = shutil.which("systemctl")
        if not executable:
            raise ProviderUnavailableError("systemctl is unavailable")
        try:
            return subprocess.run([executable, "--user", *args], capture_output=True, text=True, timeout=15, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProviderUnavailableError("systemctl could not be queried") from exc

    def status(self, unit: str) -> dict:
        result = self._run(["show", unit, "--property=ActiveState,UnitFileState,SubState", "--no-pager"])
        properties = {}
        for line in result.stdout.splitlines():
            key, _, value = line.partition("=")
            if key:
                properties[key] = value
        return {"available": result.returncode == 0, "mode": "real", "unit": unit, **properties}

    def enable(self, unit: str) -> None:
        if self._run(["enable", unit]).returncode != 0:
            raise ProviderUnavailableError("could not enable systemd user unit")

    def disable(self, unit: str) -> None:
        if self._run(["disable", unit]).returncode != 0:
            raise ProviderUnavailableError("could not disable systemd user unit")


class MockServiceProvider(BaseServiceManagerProvider):
    def status(self, unit: str) -> dict:
        return {"available": True, "mode": "mock", "unit": unit, "ActiveState": "active", "UnitFileState": "enabled", "SubState": "running"}

    def enable(self, unit: str) -> None:
        return None

    def disable(self, unit: str) -> None:
        return None
