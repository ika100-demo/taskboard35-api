"""Postgres-backed task store."""

from __future__ import annotations

from datetime import date

import structlog
from fastapi import Request

from ..db import Database, DatabaseUnavailableError
from .schemas import Task

logger = structlog.get_logger()


class TaskLimitReachedError(Exception):
    """Raised when the store already holds its maximum number of tasks."""

    def __init__(self, limit: int) -> None:
        super().__init__(f"Task limit of {limit} reached")
        self.limit = limit


class TaskStoreUnavailableError(Exception):
    """Raised when the database behind the store cannot be used."""


class TaskStore:
    """Tasks kept in Postgres; safe across processes."""

    def __init__(self, db: Database, limit: int = 1000) -> None:
        self._db = db
        self._limit = limit

    def add(self, title: str, due_date: str | None) -> Task:
        """Store a new task; raise TaskLimitReachedError at the limit."""
        due = date.fromisoformat(due_date) if due_date is not None else None
        try:
            with self._db.connection() as conn, conn.transaction():
                conn.execute("LOCK TABLE task IN EXCLUSIVE MODE")
                row = conn.execute("SELECT count(*) FROM task").fetchone()
                if row is not None and row[0] >= self._limit:
                    raise TaskLimitReachedError(self._limit)
                row = conn.execute(
                    "INSERT INTO task (title, due_date) VALUES (%s, %s) "
                    "RETURNING id, title, due_date",
                    (title, due),
                ).fetchone()
        except DatabaseUnavailableError as exc:
            raise self._unavailable(exc) from exc
        if row is None:  # INSERT ... RETURNING always yields a row
            raise TaskStoreUnavailableError("Task store unavailable")
        return _to_task(row)

    def list(self) -> list[Task]:
        """Return all tasks ordered by id."""
        try:
            with self._db.connection() as conn:
                rows = conn.execute("SELECT id, title, due_date FROM task ORDER BY id").fetchall()
        except DatabaseUnavailableError as exc:
            raise self._unavailable(exc) from exc
        return [_to_task(row) for row in rows]

    @staticmethod
    def _unavailable(exc: Exception) -> TaskStoreUnavailableError:
        logger.warning("task_store_unavailable", error=type(exc).__name__)
        return TaskStoreUnavailableError("Task store unavailable")


def _to_task(row: tuple[int, str, date | None]) -> Task:
    return Task(
        id=row[0],
        title=row[1],
        due_date=row[2].isoformat() if row[2] is not None else None,
    )


def get_task_store(request: Request) -> TaskStore:
    """FastAPI dependency returning the application's store."""
    store: TaskStore = request.app.state.task_store
    return store
