"""Provider interfaces used by services and domain logic."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Mapping

from .models import SystemMetrics


class BaseSystemProvider(ABC):
    @abstractmethod
    def get_metrics(self) -> SystemMetrics:
        raise NotImplementedError

    @abstractmethod
    def get_system_info(self) -> Mapping[str, object]:
        raise NotImplementedError


class BaseContainerProvider(ABC):
    @abstractmethod
    def list_containers(self) -> list[Mapping[str, object]]:
        raise NotImplementedError

    @abstractmethod
    def health_status(self) -> Mapping[str, object]:
        raise NotImplementedError


class BaseServiceManagerProvider(ABC):
    @abstractmethod
    def status(self, unit: str) -> Mapping[str, object]:
        raise NotImplementedError

    @abstractmethod
    def enable(self, unit: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def disable(self, unit: str) -> None:
        raise NotImplementedError


class BaseNotificationProvider(ABC):
    @abstractmethod
    def send(self, message: str) -> bool:
        raise NotImplementedError
