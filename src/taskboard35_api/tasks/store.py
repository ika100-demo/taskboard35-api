"""In-memory task store."""

from __future__ import annotations

import threading

from .schemas import Task


class TaskLimitReachedError(Exception):
    """Raised when the store already holds its maximum number of tasks."""

    def __init__(self, limit: int) -> None:
        super().__init__(f"Task limit of {limit} reached")
        self.limit = limit


class TaskStore:
    """Thread-safe in-memory list of tasks with an id counter."""

    def __init__(self, limit: int = 1000) -> None:
        self._limit = limit
        self._tasks: list[Task] = []
        self._next_id = 1
        self._lock = threading.Lock()

    def add(self, title: str, due_date: str | None) -> Task:
        """Store a new task; raise TaskLimitReachedError at the limit."""
        with self._lock:
            if len(self._tasks) >= self._limit:
                raise TaskLimitReachedError(self._limit)
            task = Task(id=self._next_id, title=title, due_date=due_date)
            self._next_id += 1
            self._tasks.append(task)
            return task

    def list(self) -> list[Task]:
        """Return a copy of all tasks in creation order."""
        with self._lock:
            return [*self._tasks]

    def clear(self) -> None:
        """Remove all tasks and reset the id counter to 1."""
        with self._lock:
            self._tasks.clear()
            self._next_id = 1


task_store = TaskStore()


def get_task_store() -> TaskStore:
    """FastAPI dependency returning the process-wide store."""
    return task_store
