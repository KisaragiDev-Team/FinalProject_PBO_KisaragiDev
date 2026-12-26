"""Domain models that do not depend on FastAPI or the operating system.

These classes carry the application's vocabulary and own their invariants.
Validation happens in constructors/mutators so services and API routes can
trust the objects they receive.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from types import MappingProxyType
from typing import Mapping


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HealthStatus(str, Enum):
    OK = "ok"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    TIMEOUT = "timeout"


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class NotificationChannel(str, Enum):
    TELEGRAM = "telegram"
    CONSOLE = "console"


@dataclass(frozen=True)
class SystemMetrics:
    """Immutable snapshot of host metrics."""

    cpu_percent: float | None
    memory_used_bytes: int | None
    memory_total_bytes: int | None
    disk_used_bytes: int | None
    disk_total_bytes: int | None
    uptime_seconds: int | None
    collected_at: datetime = field(default_factory=_utcnow)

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
        if self.cpu_percent is not None and self.cpu_percent > 100:
            raise ValueError("cpu_percent cannot be greater than 100")
        if (
            self.memory_used_bytes is not None
            and self.memory_total_bytes is not None
            and self.memory_used_bytes > self.memory_total_bytes
        ):
            raise ValueError("memory_used_bytes cannot exceed memory_total_bytes")

    @property
    def memory_percent(self) -> float | None:
        if not self.memory_total_bytes:
            return None
        if self.memory_used_bytes is None:
            return None
        return round(100.0 * self.memory_used_bytes / self.memory_total_bytes, 1)

    @property
    def disk_percent(self) -> float | None:
        if not self.disk_total_bytes:
            return None
        if self.disk_used_bytes is None:
            return None
        return round(100.0 * self.disk_used_bytes / self.disk_total_bytes, 1)

    @property
    def is_collectable(self) -> bool:
        """Whether a metrics history sample can be stored from this snapshot."""
        return (
            self.cpu_percent is not None
            and self.memory_used_bytes is not None
            and self.memory_total_bytes is not None
            and self.memory_total_bytes > 0
        )


@dataclass(frozen=True)
class ServiceStatus:
    """Status of one managed service/unit."""

    name: str
    status: HealthStatus
    enabled: bool
    detail: str = ""

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("service name cannot be empty")
        if not isinstance(self.status, HealthStatus):
            raise TypeError("status must be a HealthStatus")
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a bool")

    @property
    def is_healthy(self) -> bool:
        return self.status is HealthStatus.OK


class Server:
    """Host identity that aggregates several :class:`ServiceStatus` objects."""

    def __init__(self, name: str, platform: str) -> None:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Server name cannot be empty")
        self._name = clean_name
        self._platform = (platform or "").strip() or "unknown"
        self._services: list[ServiceStatus] = []

    @property
    def name(self) -> str:
        return self._name

    @property
    def platform(self) -> str:
        return self._platform

    @property
    def services(self) -> tuple[ServiceStatus, ...]:
        """Read-only view: callers cannot mutate the aggregate directly."""
        return tuple(self._services)

    def add_service(self, status: ServiceStatus) -> None:
        if not isinstance(status, ServiceStatus):
            raise TypeError("status must be a ServiceStatus")
        if any(existing.name == status.name for existing in self._services):
            raise ValueError(f"service already registered: {status.name}")
        self._services.append(status)

    def service(self, name: str) -> ServiceStatus | None:
        return next((item for item in self._services if item.name == name), None)

    @property
    def overall_status(self) -> HealthStatus:
        if not self._services:
            return HealthStatus.UNAVAILABLE
        if all(item.is_healthy for item in self._services):
            return HealthStatus.OK
        if any(item.is_healthy for item in self._services):
            return HealthStatus.DEGRADED
        return HealthStatus.UNAVAILABLE

    def to_dict(self) -> dict:
        return {
            "name": self._name,
            "platform": self._platform,
            "overall_status": self.overall_status.value,
            "services": [
                {
                    "name": item.name,
                    "status": item.status.value,
                    "enabled": item.enabled,
                    "detail": item.detail,
                }
                for item in self._services
            ],
        }


@dataclass(frozen=True)
class UpdateCheckResult:
    kind: str
    status: HealthStatus
    update_count: int
    details: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.kind or not self.kind.strip():
            raise ValueError("kind cannot be empty")
        if not isinstance(self.status, HealthStatus):
            raise TypeError("status must be a HealthStatus")
        if self.update_count < 0:
            raise ValueError("update_count cannot be negative")
        object.__setattr__(self, "details", MappingProxyType(dict(self.details)))

    @property
    def has_updates(self) -> bool:
        return self.status is HealthStatus.OK and self.update_count > 0


@dataclass(frozen=True)
class BackupArchive:
    name: str
    kind: str
    size_bytes: int
    sha256_status: str
    created_at: str | None = None

    ALLOWED_SHA_STATUS = {
        "verified",
        "mismatch",
        "missing_sidecar",
        "invalid_sidecar",
        "error",
        "unknown",
    }

    def __post_init__(self) -> None:
        if not self.name or not self.name.endswith(".tar.zst"):
            raise ValueError("backup archive name must end with .tar.zst")
        if self.kind not in {"daily", "weekly"}:
            raise ValueError("kind must be daily or weekly")
        if self.size_bytes < 0:
            raise ValueError("size_bytes cannot be negative")
        if self.sha256_status not in self.ALLOWED_SHA_STATUS:
            raise ValueError("invalid sha256_status")

    @property
    def is_verified(self) -> bool:
        return self.sha256_status == "verified"

    @property
    def is_over_retention(self) -> bool:
        return False


class BackupJob:
    """Lifecycle of one backup/restore job with guarded transitions."""

    TERMINAL = {JobStatus.SUCCESS, JobStatus.FAILED, JobStatus.TIMEOUT}

    def __init__(self, job_id: str, kind: str, status: JobStatus = JobStatus.QUEUED) -> None:
        if not job_id or not job_id.strip():
            raise ValueError("job_id cannot be empty")
        if not kind or not kind.strip():
            raise ValueError("kind cannot be empty")
        self._id = job_id
        self._kind = kind
        self._status = status
        self._started_at: datetime | None = None
        self._finished_at: datetime | None = None
        self._error: str | None = None

    @property
    def id(self) -> str:
        return self._id

    @property
    def kind(self) -> str:
        return self._kind

    @property
    def status(self) -> JobStatus:
        return self._status

    @property
    def started_at(self) -> datetime | None:
        return self._started_at

    @property
    def finished_at(self) -> datetime | None:
        return self._finished_at

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def is_terminal(self) -> bool:
        return self._status in self.TERMINAL

    def start(self) -> None:
        if self._status is not JobStatus.QUEUED:
            raise ValueError("only a queued job can be started")
        self._status = JobStatus.RUNNING
        self._started_at = _utcnow()

    def finish(self, ok: bool = True, *, error: str | None = None, timed_out: bool = False) -> None:
        if self._status is not JobStatus.RUNNING:
            raise ValueError("only a running job can be finished")
        if timed_out:
            self._status = JobStatus.TIMEOUT
        else:
            self._status = JobStatus.SUCCESS if ok else JobStatus.FAILED
        self._error = None if ok and not timed_out else (error or "job failed")
        self._finished_at = _utcnow()


@dataclass(frozen=True)
class Incident:
    source: str
    title: str
    severity: Severity
    occurred_at: datetime = field(default_factory=_utcnow)
    resolved: bool = False
    detail: str = ""

    def __post_init__(self) -> None:
        if not self.source.strip():
            raise ValueError("incident source cannot be empty")
        if not self.title.strip():
            raise ValueError("incident title cannot be empty")
        if not isinstance(self.severity, Severity):
            raise TypeError("severity must be a Severity")

    @classmethod
    def from_check_result(cls, kind: str, result: UpdateCheckResult) -> "Incident | None":
        if result.status is HealthStatus.OK:
            return None
        detail = str(result.details.get("error") or "")
        return cls(
            source=kind,
            title=f"{kind} update check is {result.status.value}",
            severity=Severity.CRITICAL if result.status is HealthStatus.UNAVAILABLE else Severity.WARNING,
            detail=detail[:300],
        )

    def resolve(self) -> "Incident":
        return Incident(
            source=self.source,
            title=self.title,
            severity=self.severity,
            occurred_at=self.occurred_at,
            resolved=True,
            detail=self.detail,
        )

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "title": self.title,
            "severity": self.severity.value,
            "occurred_at": self.occurred_at.isoformat(),
            "resolved": self.resolved,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class Notification:
    key: str
    message: str
    created_at: datetime = field(default_factory=_utcnow)
    sent: bool = False

    def __post_init__(self) -> None:
        if not self.key.strip():
            raise ValueError("notification key cannot be empty")
        if not self.message.strip():
            raise ValueError("notification message cannot be empty")

    def mark_sent(self) -> "Notification":
        return Notification(self.key, self.message, self.created_at, sent=True)
