"""SQLite repository for metrics history."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path


class MetricsRepository:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=5)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def initialize(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS samples (
                    ts INTEGER PRIMARY KEY,
                    cpu REAL NOT NULL,
                    mem_used INTEGER NOT NULL,
                    mem_total INTEGER NOT NULL
                )
                """
            )

    def replace_sample(self, ts: int, cpu: float, mem_used: int, mem_total: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO samples (ts, cpu, mem_used, mem_total) VALUES (?, ?, ?, ?)",
                (ts, cpu, mem_used, mem_total),
            )

    def prune(self, oldest_ts: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM samples WHERE ts < ?", (oldest_ts,))

    def latest(self) -> tuple[int, float, int, int] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT ts, cpu, mem_used, mem_total FROM samples ORDER BY ts DESC LIMIT 1"
            ).fetchone()
        return tuple(row) if row else None

    def series(self, bucket: int, since: int) -> list[tuple[int, float, int, int, int]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT (ts / ?) * ? AS b,
                       AVG(cpu), AVG(mem_used), AVG(mem_total), COUNT(*)
                FROM samples
                WHERE ts >= ?
                GROUP BY b
                ORDER BY b
                """,
                (bucket, bucket, since),
            ).fetchall()
        return rows
