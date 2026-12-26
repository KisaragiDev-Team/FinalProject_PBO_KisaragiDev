"""CPU / RAM history sampler backed by a provider and SQLite repository.

``MetricsStore`` is an application service: it asks a
:class:`BaseSystemProvider` for a :class:`SystemMetrics` snapshot, persists
collectable samples through :class:`MetricsRepository`, and serves aggregated
history to the API.  No ``/proc`` parsing or SQL lives in this module.
"""

from __future__ import annotations

import pathlib
import threading
import time

from ..core.exceptions import PersistenceError, ProviderUnavailableError
from ..domain.interfaces import BaseSystemProvider
from ..domain.models import SystemMetrics
from ..infrastructure.database.metrics_repository import MetricsRepository
from ..infrastructure.providers.factory import system_provider

RANGES = {
    "1h": (3600, 30),
    "6h": (6 * 3600, 120),
    "24h": (24 * 3600, 300),
}


class MetricsStore:
    def __init__(
        self,
        path: pathlib.Path,
        interval: int,
        retention_days: int,
        provider: BaseSystemProvider | None = None,
        repository: MetricsRepository | None = None,
    ) -> None:
        self.path = path
        self.interval = interval
        self.retention_seconds = retention_days * 86400
        self._repository = repository or MetricsRepository(path)
        self._provider = provider
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_prune = 0.0

    @property
    def repository(self) -> MetricsRepository:
        return self._repository

    def _get_provider(self) -> BaseSystemProvider:
        if self._provider is not None:
            return self._provider
        return system_provider()

    def init_db(self) -> None:
        self._repository.initialize()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.init_db()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="metrics-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    # -- sampling ------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            self.sample_once()
            self._stop.wait(self.interval)

    def sample_once(self) -> bool:
        """Collect and persist one sample; returns True when stored."""
        try:
            metrics: SystemMetrics = self._get_provider().get_metrics()
        except ProviderUnavailableError:
            return False
        if not metrics.is_collectable:
            return False
        now = int(time.time())
        try:
            self._repository.replace_sample(
                now,
                round(float(metrics.cpu_percent or 0.0), 2),
                int(metrics.memory_used_bytes or 0),
                int(metrics.memory_total_bytes or 0),
            )
            if now - self._last_prune > 3600:
                self._repository.prune(now - self.retention_seconds)
                self._last_prune = now
        except PersistenceError:
            return False
        return True

    # -- querying ------------------------------------------------------
    def latest(self) -> dict | None:
        try:
            row = self._repository.latest()
        except PersistenceError:
            return None
        if not row:
            return None
        ts, cpu, used, total = row
        return {
            "ts": ts,
            "cpu": cpu,
            "mem": round(100.0 * used / total, 2) if total else None,
            "mem_used": used,
            "mem_total": total,
        }

    def series(self, range_key: str) -> dict:
        span, bucket = RANGES.get(range_key, RANGES["1h"])
        now = int(time.time())
        since = now - span
        try:
            rows = self._repository.series(bucket, since)
        except PersistenceError:
            rows = []

        points = []
        for b, cpu, used, total, count in rows:
            total = total or 0
            points.append(
                {
                    "t": int(b),
                    "cpu": round(float(cpu), 2),
                    "mem": round(100.0 * used / total, 2) if total else None,
                    "mem_used": int(used),
                    "mem_total": int(total),
                    "samples": count,
                }
            )

        available = bool(points)
        return {
            "range": range_key if range_key in RANGES else "1h",
            "bucket_seconds": bucket,
            "interval_seconds": self.interval,
            "retention_days": round(self.retention_seconds / 86400, 1),
            "available": available,
            "reason": None if available else "no samples collected yet",
            "points": points,
        }
