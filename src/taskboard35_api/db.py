"""Postgres access: lazy null pool, timeouts, schema once per process."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from contextlib import contextmanager
from typing import Any

import psycopg
import structlog
from psycopg_pool import NullConnectionPool

logger = structlog.get_logger()


class DatabaseUnavailableError(Exception):
    """The database cannot be reached or a statement timed out."""


class Database:
    """Connects lazily from the environment; never logs the conninfo."""

    CONNECT_TIMEOUT_S = 2
    STATEMENT_TIMEOUT_MS = 2000
    POOL_WAIT_S = 1.0
    READY_WAIT_S = 0.8
    MAX_SIZE = 10

    def __init__(self, ensure_schema: Callable[[psycopg.Connection[Any]], None]) -> None:
        self._ensure_schema = ensure_schema
        self._schema_ready = False
        self._pool: NullConnectionPool[psycopg.Connection[Any]] | None = None
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="db-ready")

    def _get_pool(self) -> NullConnectionPool[psycopg.Connection[Any]]:
        with self._lock:
            if self._pool is None:
                pool: NullConnectionPool[psycopg.Connection[Any]] = NullConnectionPool(
                    os.environ.get("DATABASE_URL") or "",
                    kwargs={
                        "connect_timeout": self.CONNECT_TIMEOUT_S,
                        "options": f"-c statement_timeout={self.STATEMENT_TIMEOUT_MS}",
                        "application_name": "taskboard35-api",
                    },
                    max_size=self.MAX_SIZE,
                    timeout=self.POOL_WAIT_S,
                    open=False,
                )
                pool.open()
                self._pool = pool
            return self._pool

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection[Any]]:
        """Yield a pooled connection; outages raise DatabaseUnavailableError."""
        try:
            with self._get_pool().connection() as conn:
                if not self._schema_ready:
                    self._ensure_schema(conn)
                    self._schema_ready = True
                    logger.info("schema_ensured")
                yield conn
        except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
            logger.warning("database_unavailable", error=type(exc).__name__)
            raise DatabaseUnavailableError("Database unavailable") from exc

    def _probe(self) -> None:
        with self.connection() as conn:
            conn.execute("SELECT 1")

    def check_ready(self) -> bool:
        """True when SELECT 1 succeeds within READY_WAIT_S."""
        try:
            future = self._executor.submit(self._probe)
            future.result(timeout=self.READY_WAIT_S)
        except (FutureTimeoutError, DatabaseUnavailableError):
            return False
        except Exception as exc:  # noqa: BLE001 - readiness must never raise
            logger.warning("database_unavailable", error=type(exc).__name__)
            return False
        return True

    def close(self) -> None:
        """Close the pool (if opened) and the probe executor."""
        with self._lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.close()
        self._executor.shutdown(wait=False)
