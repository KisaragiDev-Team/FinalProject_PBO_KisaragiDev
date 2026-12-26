"""Domain models that do not depend on FastAPI or the operating system."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Mapping


class HealthStatus(str, Enum):
    OK = "ok"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class SystemMetrics:
    """Immutable snapshot of host metrics."""

    cpu_percent: float | None
    memory_used_bytes: int | None
    memory_total_bytes: int | None
    disk_used_bytes: int | None
    disk_total_bytes: int | None
    uptime_seconds: int | None
    collected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        for name, value in (
            ("cpu_percent", self.cpu_percent),
            ("memory_used_bytes", self.memory_used_bytes),
            ("memory_total_bytes", self.memory_total_bytes),
            ("disk_used_bytes", self.disk_used_bytes),
            ("disk_total_bytes", self.disk_total_bytes),
            ("uptime_seconds", self.uptime_seconds),
        ):
            if value is not None and value < 0:
                raise ValueError(f"{name} cannot be negative")


@dataclass
class Server:
    """Host identity and status aggregation."""

    name: str
    platform: str
    services: list[ServiceStatus] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Server name cannot be empty")

    def add_service(self, status: ServiceStatus) -> None:
        if not isinstance(status, ServiceStatus):
            raise TypeError("status must be a ServiceStatus")
        self.services.append(status)


@dataclass(frozen=True)
class ServiceStatus:
    name: str
    status: HealthStatus
    enabled: bool
    detail: str = ""


@dataclass(frozen=True)
class UpdateCheckResult:
    kind: str
    status: HealthStatus
    update_count: int
    details: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.update_count < 0:
            raise ValueError("update_count cannot be negative")


@dataclass(frozen=True)
class BackupArchive:
    name: str
    kind: str
    size_bytes: int
    sha256_status: str

    def __post_init__(self) -> None:
        if self.kind not in {"daily", "weekly"}:
            raise ValueError("kind must be daily or weekly")
        if self.size_bytes < 0:
            raise ValueError("size_bytes cannot be negative")
