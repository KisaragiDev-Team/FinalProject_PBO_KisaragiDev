"""Host snapshot facade.

The platform-specific implementation lives in
``infrastructure.providers.system`` and is selected by the provider factory.
Business/API code calls this facade and never reads ``/proc`` directly.
"""

from __future__ import annotations

from .monitoring import get_monitoring_service


def snapshot() -> dict:
    """Return the host snapshot in the dashboard JSON shape."""
    return get_monitoring_service().system_snapshot()
