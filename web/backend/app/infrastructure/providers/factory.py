"""Provider factory for explicit production/mock/platform selection.

Selection rules:

* ``HM_WEB_PROVIDER_MODE=auto`` uses the real platform providers (Arch on
  Linux, native Windows on Windows, real Docker/systemd).
* ``HM_WEB_PROVIDER_MODE=mock`` uses explicit in-memory mock providers.
* Unix defaults to ``auto``.  Windows defaults to ``mock`` so native Windows
  development works without Docker Desktop/WSL, and the mode is always
  exposed through ``/api/health``.
"""

from __future__ import annotations

import os
import platform

from ...core.exceptions import ConfigurationError
from ...domain.interfaces import (
    BaseContainerProvider,
    BasePackageManagerProvider,
    BaseSchedulerProvider,
    BaseServiceManagerProvider,
    BaseSystemProvider,
)
from .container import MockDockerProvider, RealDockerProvider
from .package import (
    ArchPacmanProvider,
    MockPackageManagerProvider,
    WindowsPackageManagerProvider,
)
from .scheduler import MockSchedulerProvider, SystemdSchedulerProvider
from .service import MockServiceProvider, SystemdServiceProvider
from .system import ArchSystemProvider, MockSystemProvider, WindowsSystemProvider


def provider_mode() -> str:
    mode = os.environ.get("HM_WEB_PROVIDER_MODE", "").strip().lower()
    if mode:
        if mode not in {"auto", "real", "mock"}:
            raise ConfigurationError("HM_WEB_PROVIDER_MODE must be auto, real, or mock")
        return mode
    return "mock" if platform.system() == "Windows" else "auto"


def _is_mock() -> bool:
    return provider_mode() == "mock"


def system_provider() -> BaseSystemProvider:
    if _is_mock():
        return MockSystemProvider()
    if platform.system() == "Windows":
        return WindowsSystemProvider()
    return ArchSystemProvider()


def package_manager_provider() -> BasePackageManagerProvider:
    if _is_mock():
        return MockPackageManagerProvider()
    if platform.system() == "Windows":
        return WindowsPackageManagerProvider()
    return ArchPacmanProvider()


def container_provider() -> BaseContainerProvider:
    if _is_mock():
        return MockDockerProvider()
    return RealDockerProvider()


def service_provider() -> BaseServiceManagerProvider:
    if _is_mock() or platform.system() == "Windows":
        if not _is_mock():
            # Real systemd is not available on Windows; explicit real mode on
            # Windows still cannot manage systemd units.
            return MockServiceProvider()
        return MockServiceProvider()
    return SystemdServiceProvider()


def scheduler_provider() -> BaseSchedulerProvider:
    if _is_mock() or platform.system() == "Windows":
        return MockSchedulerProvider()
    return SystemdSchedulerProvider()
