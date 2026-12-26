"""Container providers; real Docker is never implicit in mock mode."""

from __future__ import annotations

import shutil
import subprocess

from ...core.exceptions import ProviderUnavailableError
from ...domain.interfaces import BaseContainerProvider


class RealDockerProvider(BaseContainerProvider):
    def list_containers(self) -> list[dict]:
        executable = shutil.which("docker")
        if not executable:
            raise ProviderUnavailableError("Docker CLI is unavailable")
        try:
            result = subprocess.run(
                [executable, "ps", "-a", "--format", "{{json .}}"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProviderUnavailableError("Docker CLI could not be queried") from exc
        if result.returncode != 0:
            raise ProviderUnavailableError("Docker daemon is unavailable")
        containers = []
        import json
        for line in result.stdout.splitlines():
            if line.strip():
                try:
                    containers.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return containers

    def health_status(self) -> dict:
        try:
            containers = self.list_containers()
        except ProviderUnavailableError:
            raise
        return {"available": True, "mode": "real", "containers": len(containers)}


class MockDockerProvider(BaseContainerProvider):
    def list_containers(self) -> list[dict]:
        return [
            {"Names": "mock-homelab", "State": "running", "Status": "mocked", "Image": "mock/image:latest"},
            {"Names": "mock-database", "State": "running", "Status": "mocked", "Image": "mock/postgres:latest"},
        ]

    def health_status(self) -> dict:
        return {"available": True, "mode": "mock", "containers": 2, "note": "Explicit development mock data"}
