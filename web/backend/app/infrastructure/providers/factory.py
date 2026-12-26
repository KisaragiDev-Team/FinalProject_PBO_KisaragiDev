"""Provider factory for explicit production/mock/platform selection."""

from __future__ import annotations

import os
import platform

from .container import MockDockerProvider, RealDockerProvider
from .service import MockServiceProvider, SystemdServiceProvider
from .system import ArchSystemProvider, WindowsSystemProvider


def provider_mode() -> str:
    mode = os.environ.get("HM_WEB_PROVIDER_MODE", "").strip().lower()
    if mode:
        if mode not in {"auto", "real", "mock"}:
            raise ValueError("HM_WEB_PROVIDER_MODE must be auto, real, or mock")
        return mode
    return "mock" if platform.system() == "Windows" else "auto"


def system_provider():
    if platform.system() == "Windows":
        return WindowsSystemProvider()
    return ArchSystemProvider()


def container_provider():
    mode = provider_mode()
    if mode == "mock":
        return MockDockerProvider()
    return RealDockerProvider()


def service_provider():
    mode = provider_mode()
    if mode == "mock":
        return MockServiceProvider()
    return SystemdServiceProvider()
