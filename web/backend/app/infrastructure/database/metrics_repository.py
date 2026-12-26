"""SQLite repository for metrics history."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator

from ...core.exceptions import PersistenceError


class MetricsRepository:
    """Data-access layer for the ``samples`` table.

    Connections are short-lived and always closed; WAL mode keeps concurrent
    dashboard reads from blocking the sampler's writes.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PersistenceError(f"direktori database tidak dapat dibuat: {exc}") from exc

    @property
    def path(self) -> Path:
        return self._path

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                conn = sqlite3.connect(self._path, timeout=5)
            except sqlite3.Error as exc:
                raise PersistenceError("database tidak dapat dibuka") from exc
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
                with conn:
                    yield conn
            except sqlite3.Error as exc:
                raise PersistenceError("operasi database gagal") from exc
            finally:
                conn.close()

    def initialize(self) -> None:
        with self._connection() as conn:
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
        with self._connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO samples (ts, cpu, mem_used, mem_total) VALUES (?, ?, ?, ?)",
                (ts, cpu, mem_used, mem_total),
            )

    def prune(self, oldest_ts: int) -> None:
        with self._connection() as conn:
            conn.execute("DELETE FROM samples WHERE ts < ?", (oldest_ts,))

    def latest(self) -> tuple[int, float, int, int] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT ts, cpu, mem_used, mem_total FROM samples ORDER BY ts DESC LIMIT 1"
            ).fetchone()
        return tuple(row) if row else None

    def series(self, bucket: int, since: int) -> list[tuple[int, float, int, int, int]]:
        with self._connection() as conn:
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

    def count(self) -> int:
        with self._connection() as conn:
            row = conn.execute("SELECT COUNT(*) FROM samples").fetchone()
        return int(row[0]) if row else 0
