"""Unit tests for the Postgres-backed TaskStore."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from taskboard35_api.db import Database
from taskboard35_api.tasks.schema import ensure_schema
from taskboard35_api.tasks.store import (
    TaskLimitReachedError,
    TaskStore,
    TaskStoreUnavailableError,
)


@pytest.fixture()
def database() -> Iterator[Database]:
    db = Database(ensure_schema)
    yield db
    db.close()


def test_ids_increase_from_one(database: Database) -> None:
    store = TaskStore(database)
    assert [store.add(t, None).id for t in "abc"] == [1, 2, 3]


def test_list_is_in_creation_order_with_due_dates(database: Database) -> None:
    store = TaskStore(database)
    store.add("a", "2026-01-01")
    store.add("b", None)
    listed = store.list()
    assert [t.title for t in listed] == ["a", "b"]
    assert [t.due_date for t in listed] == ["2026-01-01", None]


def test_limit_raises_without_storing(database: Database) -> None:
    store = TaskStore(database, limit=2)
    store.add("a", None)
    store.add("b", None)
    with pytest.raises(TaskLimitReachedError, match="Task limit of 2 reached"):
        store.add("c", None)
    assert [t.title for t in store.list()] == ["a", "b"]


def test_ids_continue_after_a_new_store(database: Database) -> None:
    TaskStore(database).add("a", None)
    other = Database(ensure_schema)
    try:
        assert TaskStore(other).add("b", None).id == 2
    finally:
        other.close()


def test_unavailable_database_maps_to_store_error(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres@127.0.0.1:1/none")
    store = TaskStore(database)
    with pytest.raises(TaskStoreUnavailableError, match="Task store unavailable"):
        store.list()
    with pytest.raises(TaskStoreUnavailableError):
        store.add("a", None)
