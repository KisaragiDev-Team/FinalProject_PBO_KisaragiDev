"""Platform-specific system providers.

Each provider returns the same :class:`SystemMetrics` domain object and the
same dashboard snapshot shape.  Services only depend on
:class:`BaseSystemProvider`, never on ``/proc`` or Windows APIs directly.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import socket
import threading
import time
from datetime import datetime, timezone

from ...domain.interfaces import BasePackageManagerProvider, BaseSystemProvider
from ...domain.models import SystemMetrics
from .package import ArchPacmanProvider, MockPackageManagerProvider, WindowsPackageManagerProvider

_MEMINFO_UNIT = 1024


def _human_uptime(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    days, rem = divmod(int(seconds), 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days} hari {hours} jam"
    if hours:
        return f"{hours} jam {minutes} menit"
    return f"{minutes} menit"


class ArchSystemProvider(BaseSystemProvider):
    """Arch Linux implementation backed by ``/proc``, ``/sys`` and pacman."""

    def __init__(self, package_manager: BasePackageManagerProvider | None = None) -> None:
        self._package_manager = package_manager or ArchPacmanProvider()
        self._cpu_lock = threading.Lock()
        self._cpu_cache: tuple[float, float | None] | None = None

    @property
    def mode(self) -> str:
        return "real"

    # -- public contract -------------------------------------------------
    def get_metrics(self) -> SystemMetrics:
        memory = self._memory()
        try:
            disk = shutil.disk_usage("/")
            disk_used, disk_total = disk.used, disk.total
        except OSError:
            disk_used = disk_total = None
        return SystemMetrics(
            cpu_percent=self._cpu_percent(),
            memory_used_bytes=memory.get("used"),
            memory_total_bytes=memory.get("total"),
            disk_used_bytes=disk_used,
            disk_total_bytes=disk_total,
            uptime_seconds=self._uptime_seconds(),
        )

    def get_system_info(self) -> dict:
        return {
            "hostname": socket.gethostname(),
            "platform": "linux",
            "system": "Arch Linux",
            "release": platform.release(),
            "collected_at": datetime.now(timezone.utc).isoformat(),
        }

    def get_snapshot(self) -> dict:
        running_kernel = platform.release()
        installed_kernel = self._package_manager.installed_kernel()
        reboot_required = None
        if installed_kernel:
            reboot_required = self._normalize_kernel(installed_kernel) != running_kernel

        load1 = load5 = load15 = None
        if hasattr(os, "getloadavg"):
            try:
                load1, load5, load15 = os.getloadavg()
            except OSError:
                pass

        uptime_seconds = self._uptime_seconds()
        return {
            "hostname": socket.gethostname(),
            "os": self._os_release(),
            "kernel": {
                "running": running_kernel,
                "installed": installed_kernel,
                "reboot_required": reboot_required,
            },
            "cpu": {
                "percent": self._cpu_percent(),
                "cores": os.cpu_count(),
                "load": {"1m": load1, "5m": load5, "15m": load15},
            },
            "memory": self._memory_snapshot(),
            "disk": self._disk(),
            "uptime": {
                "seconds": uptime_seconds,
                "human": _human_uptime(uptime_seconds),
                "boot_time": self._boot_time(),
            },
            "collected_at": datetime.now(timezone.utc).isoformat(),
        }

    # -- internals -------------------------------------------------------
    @staticmethod
    def _normalize_kernel(version: str) -> str:
        # package: 7.3.4.arch1-1  ->  running style: 7.3.4-arch1-1
        return version.replace(".arch", "-arch")

    def _cpu_percent(self) -> float | None:
        now = time.time()
        with self._cpu_lock:
            if self._cpu_cache and now - self._cpu_cache[0] < 2.0:
                return self._cpu_cache[1]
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
        value = round(max(0.0, min(100.0, 100.0 * (delta - (idle_b - idle_a)) / delta)), 1)
        with self._cpu_lock:
            self._cpu_cache = (now, value)
        return value

    @staticmethod
    def _meminfo() -> dict[str, int]:
        info: dict[str, int] = {}
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as handle:
                for line in handle:
                    key, _, rest = line.partition(":")
                    try:
                        info[key] = int(rest.strip().split()[0]) * _MEMINFO_UNIT
                    except (IndexError, ValueError):
                        continue
        except OSError:
            return {}
        return info

    def _memory(self) -> dict[str, int | None]:
        info = self._meminfo()
        total = info.get("MemTotal")
        if not total:
            return {"total": None, "used": None, "available": None, "percent": None}
        available = info.get("MemAvailable")
        if available is None:
            available = info.get("MemFree", 0)
        used = max(total - available, 0)
        return {"total": total, "used": used, "available": available, "percent": round(100.0 * used / total, 1)}

    def _memory_snapshot(self) -> dict:
        info = self._meminfo()
        memory = self._memory()
        swap_total = info.get("SwapTotal")
        swap_free = info.get("SwapFree")
        swap_used = None
        if swap_total:
            swap_used = (swap_total - (swap_free or 0)) or None
        return {
            **memory,
            "swap_total": swap_total,
            "swap_used": swap_used,
        }

    @staticmethod
    def _disk() -> dict:
        try:
            usage = shutil.disk_usage("/")
        except OSError:
            return {"total": None, "used": None, "free": None, "percent": None}
        return {
            "total": usage.total,
            "used": usage.used,
            "free": usage.free,
            "percent": round(100.0 * usage.used / usage.total, 1) if usage.total else None,
        }

    @staticmethod
    def _os_release() -> dict:
        data: dict[str, str] = {}
        try:
            with open("/etc/os-release", "r", encoding="utf-8") as handle:
                for line in handle:
                    key, _, value = line.strip().partition("=")
                    data[key] = value.strip().strip('"')
        except OSError:
            pass
        return {
            "name": data.get("PRETTY_NAME") or data.get("NAME") or "Unknown",
            "id": data.get("ID"),
            "version": data.get("VERSION_ID"),
        }

    @staticmethod
    def _uptime_seconds() -> int | None:
        try:
            with open("/proc/uptime", "r", encoding="utf-8") as handle:
                return int(float(handle.readline().split()[0]))
        except (OSError, ValueError, IndexError):
            return None

    @staticmethod
    def _boot_time() -> str | None:
        try:
            with open("/proc/stat", "r", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("btime "):
                        ts = int(line.split()[1])
                        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        except (OSError, ValueError, IndexError):
            pass
        return None


class WindowsSystemProvider(BaseSystemProvider):
    """Native Windows metrics using only Python stdlib and Win32 APIs.

    CPU load average and installed-kernel reboot checks do not exist on
    Windows; those fields stay ``None`` and the UI shows them as unavailable.
    Memory and uptime are read through ``kernel32`` so no WSL or psutil is
    needed.
    """

    def __init__(self, package_manager: BasePackageManagerProvider | None = None) -> None:
        self._package_manager = package_manager or WindowsPackageManagerProvider()

    @property
    def mode(self) -> str:
        return "real"

    class _MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    def _memory(self) -> tuple[int | None, int | None, float | None]:
        try:
            status = self._MemoryStatusEx()
            status.dwLength = ctypes.sizeof(self._MemoryStatusEx)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None, None, None
            total = int(status.ullTotalPhys)
            available = int(status.ullAvailPhys)
            used = max(total - available, 0)
            percent = round(100.0 * used / total, 1) if total else None
            return used, total, percent
        except (AttributeError, OSError, ValueError):
            return None, None, None

    @staticmethod
    def _uptime() -> int | None:
        try:
            return int(ctypes.windll.kernel32.GetTickCount64() // 1000)
        except (AttributeError, OSError, ValueError):
            return None

    @staticmethod
    def _disk() -> dict:
        root = os.getenv("SystemDrive", "C:") + os.sep
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            return {"total": None, "used": None, "free": None, "percent": None}
        return {
            "total": usage.total,
            "used": usage.used,
            "free": usage.free,
            "percent": round(100.0 * usage.used / usage.total, 1) if usage.total else None,
        }

    def get_metrics(self) -> SystemMetrics:
        used, total, _ = self._memory()
        disk = self._disk()
        return SystemMetrics(
            cpu_percent=None,
            memory_used_bytes=used,
            memory_total_bytes=total,
            disk_used_bytes=disk["used"],
            disk_total_bytes=disk["total"],
            uptime_seconds=self._uptime(),
        )

    def get_system_info(self) -> dict:
        return {
            "hostname": socket.gethostname(),
            "platform": "windows",
            "system": platform.system(),
            "release": platform.release(),
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "note": (
                "Native Windows development mode; Linux-only metrics "
                "(CPU percent, load average, reboot flag) are unavailable."
            ),
        }

    def get_snapshot(self) -> dict:
        used, total, percent = self._memory()
        disk = self._disk()
        uptime = self._uptime()
        boot_time = None
        if uptime is not None:
            boot_time = datetime.fromtimestamp(time.time() - uptime, tz=timezone.utc).isoformat()
        return {
            "hostname": socket.gethostname(),
            "os": {"name": f"{platform.system()} {platform.release()}", "id": "windows", "version": platform.version()},
            "kernel": {"running": platform.release(), "installed": None, "reboot_required": None},
            "cpu": {
                "percent": None,
                "cores": os.cpu_count(),
                "load": {"1m": None, "5m": None, "15m": None},
            },
            "memory": {
                "total": total,
                "used": used,
                "available": (total - used) if total is not None and used is not None else None,
                "percent": percent,
                "swap_total": None,
                "swap_used": None,
            },
            "disk": disk,
            "uptime": {"seconds": uptime, "human": _human_uptime(uptime), "boot_time": boot_time},
            "collected_at": datetime.now(timezone.utc).isoformat(),
        }


class MockSystemProvider(BaseSystemProvider):
    """Deterministic host data for explicit mock/development mode."""

    def __init__(self, package_manager: BasePackageManagerProvider | None = None) -> None:
        self._package_manager = package_manager or MockPackageManagerProvider()
        self._started = time.time()

    @property
    def mode(self) -> str:
        return "mock"

    def get_metrics(self) -> SystemMetrics:
        tick = int(time.time() // 5)
        cpu = round(18.0 + (tick % 17), 1)
        total = 16 * 1024**3
        used = 6 * 1024**3 + (tick % 5) * 256 * 1024**2
        disk_total = 512 * 1024**3
        disk_used = 210 * 1024**3
        return SystemMetrics(
            cpu_percent=cpu,
            memory_used_bytes=used,
            memory_total_bytes=total,
            disk_used_bytes=disk_used,
            disk_total_bytes=disk_total,
            uptime_seconds=int(86400 * 3 + (time.time() - self._started)),
        )

    def get_system_info(self) -> dict:
        return {
            "hostname": "mock-arch",
            "platform": "mock",
            "system": "Mock Arch Linux",
            "release": "6.12.1-arch1-1",
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "note": "Explicit mock provider (HM_WEB_PROVIDER_MODE=mock).",
        }

    def get_snapshot(self) -> dict:
        metrics = self.get_metrics()
        return {
            "hostname": "mock-arch",
            "os": {"name": "Mock Arch Linux", "id": "arch", "version": "rolling"},
            "kernel": {
                "running": "6.12.1-arch1-1",
                "installed": self._package_manager.installed_kernel(),
                "reboot_required": False,
            },
            "cpu": {
                "percent": metrics.cpu_percent,
                "cores": 8,
                "load": {"1m": 0.42, "5m": 0.35, "15m": 0.28},
            },
            "memory": {
                "total": metrics.memory_total_bytes,
                "used": metrics.memory_used_bytes,
                "available": (metrics.memory_total_bytes or 0) - (metrics.memory_used_bytes or 0),
                "percent": metrics.memory_percent,
                "swap_total": 2 * 1024**3,
                "swap_used": 128 * 1024**2,
            },
            "disk": {
                "total": metrics.disk_total_bytes,
                "used": metrics.disk_used_bytes,
                "free": (metrics.disk_total_bytes or 0) - (metrics.disk_used_bytes or 0),
                "percent": metrics.disk_percent,
            },
            "uptime": {
                "seconds": metrics.uptime_seconds,
                "human": _human_uptime(metrics.uptime_seconds),
                "boot_time": datetime.fromtimestamp(time.time() - (metrics.uptime_seconds or 0), tz=timezone.utc).isoformat(),
            },
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "mock": True,
        }
