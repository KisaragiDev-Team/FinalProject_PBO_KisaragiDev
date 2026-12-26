"""Container providers; real Docker is never implicit in mock mode."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Mapping

from ...core.exceptions import ProviderUnavailableError
from ...domain.interfaces import BaseContainerProvider


class RealDockerProvider(BaseContainerProvider):
    """Query the local Docker CLI without changing containers or images."""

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
        containers: list[dict] = []
        for line in result.stdout.splitlines():
            if line.strip():
                try:
                    containers.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return containers

    def health_status(self) -> Mapping[str, object]:
        containers = self.list_containers()
        return {"available": True, "mode": "real", "containers": len(containers)}


class MockDockerProvider(BaseContainerProvider):
    """Explicit mock data for Windows development and automated tests."""

    def list_containers(self) -> list[dict]:
        return [
            {
                "Names": "mock-homelab",
                "State": "running",
                "Status": "mocked",
                "Image": "mock/homelab-manager:latest",
            },
            {
                "Names": "mock-database",
                "State": "running",
                "Status": "mocked",
                "Image": "mock/postgres:17",
            },
        ]

    def health_status(self) -> Mapping[str, object]:
        return {
            "available": True,
            "mode": "mock",
            "containers": 2,
            "note": "Explicit development mock data",
        }
