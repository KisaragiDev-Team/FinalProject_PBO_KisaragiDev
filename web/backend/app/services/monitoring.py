"""Application monitoring service composed from platform providers.

``MonitoringService`` demonstrates composition/aggregation: it owns provider
objects and a :class:`Server` aggregate, while callers only see domain objects
and JSON-shaped dictionaries.
"""

from __future__ import annotations

from ..core.exceptions import ProviderUnavailableError
from ..domain.interfaces import (
    BaseContainerProvider,
    BaseServiceManagerProvider,
    BaseSystemProvider,
)
from ..domain.models import HealthStatus, Server, ServiceStatus, SystemMetrics
from ..infrastructure.providers import factory

WEB_UNIT = "homelab-manager-web.service"


class MonitoringService:
    def __init__(
        self,
        system_provider: BaseSystemProvider,
        container_provider: BaseContainerProvider,
        service_provider: BaseServiceManagerProvider,
    ) -> None:
        self._system = system_provider
        self._containers = container_provider
        self._services = service_provider

    @property
    def provider_mode(self) -> str:
        return factory.provider_mode()

    @property
    def system_provider(self) -> BaseSystemProvider:
        return self._system

    def system_snapshot(self) -> dict:
        snapshot = dict(self._system.get_snapshot())
        snapshot["provider_mode"] = self.provider_mode
        snapshot["system_provider_mode"] = self._system.mode
        return snapshot

    def metrics(self) -> SystemMetrics:
        return self._system.get_metrics()

    def container_health(self) -> dict:
        try:
            health = dict(self._containers.health_status())
        except ProviderUnavailableError as exc:
            return {
                "available": False,
                "mode": "real",
                "error": str(exc),
                "containers": 0,
            }
        health.setdefault("mode", self.provider_mode)
        return health

    def service_status(self) -> ServiceStatus:
        try:
            info = self._services.status(WEB_UNIT)
        except ProviderUnavailableError as exc:
            return ServiceStatus(
                name=WEB_UNIT,
                status=HealthStatus.UNAVAILABLE,
                enabled=False,
                detail=str(exc),
            )
        active = info.get("ActiveState") == "active"
        return ServiceStatus(
            name=WEB_UNIT,
            status=HealthStatus.OK if active else HealthStatus.DEGRADED,
            enabled=info.get("UnitFileState") == "enabled",
            detail=str(info.get("SubState") or info.get("mode") or ""),
        )

    def server(self) -> Server:
        info = self._system.get_system_info()
        server = Server(str(info.get("hostname") or "unknown"), str(info.get("platform") or "unknown"))
        server.add_service(self.service_status())
        container = self.container_health()
        server.add_service(
            ServiceStatus(
                name="docker",
                status=HealthStatus.OK if container.get("available") else HealthStatus.UNAVAILABLE,
                enabled=bool(container.get("available")),
                detail=str(container.get("mode") or container.get("error") or ""),
            )
        )
        return server

    def server_overview(self) -> dict:
        return self.server().to_dict()


def get_monitoring_service() -> MonitoringService:
    """Build a service with providers selected from configuration/platform."""
    return MonitoringService(
        system_provider=factory.system_provider(),
        container_provider=factory.container_provider(),
        service_provider=factory.service_provider(),
    )
