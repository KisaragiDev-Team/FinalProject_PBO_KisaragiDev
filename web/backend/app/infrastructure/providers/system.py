"""Platform-specific system providers."""

from __future__ import annotations

import os
import platform
import shutil
import socket
import time
from datetime import datetime, timezone

from ...core.exceptions import ProviderUnavailableError
from ...domain.interfaces import BaseSystemProvider
from ...domain.models import SystemMetrics


class ArchSystemProvider(BaseSystemProvider):
    def get_metrics(self) -> SystemMetrics:
        cpu = self._cpu_percent()
        memory = self._memory()
        disk_usage = shutil.disk_usage("/")
        uptime = self._uptime()
        return SystemMetrics(
            cpu_percent=cpu,
            memory_used_bytes=memory[0],
            memory_total_bytes=memory[1],
            disk_used_bytes=disk_usage.used,
            disk_total_bytes=disk_usage.total,
            uptime_seconds=uptime,
        )

    def get_system_info(self) -> dict:
        return {
            "hostname": socket.gethostname(),
            "platform": "linux",
            "system": "Arch Linux",
            "release": platform.release(),
            "collected_at": datetime.now(timezone.utc).isoformat(),
        }

    def _cpu_percent(self) -> float | None:
        try:
            with open("/proc/stat", "r", encoding="utf-8") as handle:
                first = [int(v) for v in handle.readline().split()[1:]]
            time.sleep(0.2)
            with open("/proc/stat", "r", encoding="utf-8") as handle:
                second = [int(v) for v in handle.readline().split()[1:]]
        except (OSError, ValueError, IndexError):
            return None
        idle_a = first[3] + (first[4] if len(first) > 4 else 0)
        idle_b = second[3] + (second[4] if len(second) > 4 else 0)
        total_a, total_b = sum(first), sum(second)
        delta = total_b - total_a
        if delta <= 0:
            return None
        return round(max(0.0, min(100.0, 100.0 * (delta - (idle_b - idle_a)) / delta)), 1)

    def _memory(self) -> tuple[int | None, int | None]:
        info: dict[str, int] = {}
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as handle:
                for line in handle:
                    key, _, rest = line.partition(":")
                    try:
                        info[key] = int(rest.strip().split()[0]) * 1024
                    except (IndexError, ValueError):
                        continue
        except OSError:
            return None, None
        total = info.get("MemTotal")
        available = info.get("MemAvailable", info.get("MemFree", 0))
        if not total:
            return None, None
        return max(total - available, 0), total

    def _uptime(self) -> int | None:
        try:
            with open("/proc/uptime", "r", encoding="utf-8") as handle:
                return int(float(handle.readline().split()[0]))
        except (OSError, ValueError, IndexError):
            return None


class WindowsSystemProvider(BaseSystemProvider):
    def get_metrics(self) -> SystemMetrics:
        disk_usage = shutil.disk_usage(os.getenv("SystemDrive", "C:\\") + "\\")
        return SystemMetrics(
            cpu_percent=None,
            memory_used_bytes=None,
            memory_total_bytes=None,
            disk_used_bytes=disk_usage.used,
            disk_total_bytes=disk_usage.total,
            uptime_seconds=None,
        )

    def get_system_info(self) -> dict:
        return {
            "hostname": socket.gethostname(),
            "platform": "windows",
            "system": platform.system(),
            "release": platform.release(),
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "note": "Native Windows development mode; Linux-only metrics are unavailable without mock/provider integration.",
        }
