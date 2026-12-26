"""Read-only package manager providers."""

from __future__ import annotations

import shutil

from ...domain.interfaces import BasePackageManagerProvider
from ...services import commands


class ArchPacmanProvider(BasePackageManagerProvider):
    """Query the local pacman database without changing it."""

    @property
    def name(self) -> str:
        return "pacman"

    def is_available(self) -> bool:
        return shutil.which("pacman") is not None

    def installed_kernel(self) -> str | None:
        if not self.is_available():
            return None
        result = commands.run(["pacman", "-Q", "linux"], timeout=8)
        if not result["ok"]:
            return None
        parts = result["stdout"].split()
        return parts[1] if len(parts) >= 2 else None


class WindowsPackageManagerProvider(BasePackageManagerProvider):
    """Windows has no pacman; keep the contract explicit and safe."""

    @property
    def name(self) -> str:
        return "unsupported"

    def is_available(self) -> bool:
        return False

    def installed_kernel(self) -> str | None:
        return None


class MockPackageManagerProvider(BasePackageManagerProvider):
    """Explicit mock used in development/test provider mode."""

    @property
    def name(self) -> str:
        return "mock-pacman"

    def is_available(self) -> bool:
        return True

    def installed_kernel(self) -> str | None:
        return "mock-kernel-6.12.1-1"
