"""Provider interfaces used by services and domain logic.

Business logic depends on these abstract contracts rather than on Linux,
Windows, Docker or systemd directly.  Concrete implementations live in
``app.infrastructure.providers`` and are selected by the factory.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Mapping, Sequence

from .models import Notification, SystemMetrics


class BaseSystemProvider(ABC):
    """Host information and metrics provider."""

    @property
    @abstractmethod
    def mode(self) -> str:
        """``real`` for OS integration, ``mock`` for explicit development data."""

    @abstractmethod
    def get_metrics(self) -> SystemMetrics:
        raise NotImplementedError

    @abstractmethod
    def get_system_info(self) -> Mapping[str, object]:
        raise NotImplementedError

    @abstractmethod
    def get_snapshot(self) -> dict:
        """Complete host snapshot shaped for the dashboard API."""
        raise NotImplementedError


class BasePackageManagerProvider(ABC):
    """Read-only package database integration."""

    @property
    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def installed_kernel(self) -> str | None:
        raise NotImplementedError


class BaseContainerProvider(ABC):
    """Container runtime integration."""

    @abstractmethod
    def list_containers(self) -> list[Mapping[str, object]]:
        raise NotImplementedError

    @abstractmethod
    def health_status(self) -> Mapping[str, object]:
        raise NotImplementedError


class BaseServiceManagerProvider(ABC):
    """Process/service manager integration (systemd user on production)."""

    @abstractmethod
    def status(self, unit: str) -> Mapping[str, object]:
        raise NotImplementedError

    @abstractmethod
    def show(self, unit: str, properties: Sequence[str]) -> dict[str, str]:
        raise NotImplementedError

    @abstractmethod
    def enable(self, unit: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def disable(self, unit: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def daemon_reload(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def restart(self, unit: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def set_enabled_now(self, unit: str, enabled: bool) -> None:
        raise NotImplementedError


class BaseSchedulerProvider(ABC):
    """Timer/drop-in storage integration used by the scheduler service."""

    @property
    @abstractmethod
    def mode(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def show_unit(self, unit: str, properties: Sequence[str]) -> dict[str, str]:
        raise NotImplementedError

    @abstractmethod
    def dropin_path(self, unit: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def has_dropin(self, unit: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def write_dropin(self, unit: str, content: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def daemon_reload(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def restart(self, unit: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def set_enabled_now(self, unit: str, enabled: bool) -> None:
        raise NotImplementedError


class BaseNotificationProvider(ABC):
    """Notification delivery channel."""

    @property
    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def send(self, notification: Notification) -> bool:
        raise NotImplementedError
