"""Unit tests for the in-memory TaskStore."""

from __future__ import annotations

import pytest

from taskboard35_api.tasks.store import TaskLimitReachedError, TaskStore


def test_ids_increase_from_one() -> None:
    store = TaskStore()
    assert [store.add(t, None).id for t in "abc"] == [1, 2, 3]


def test_list_is_in_creation_order_and_a_copy() -> None:
    store = TaskStore()
    store.add("a", "2026-01-01")
    store.add("b", None)
    listed = store.list()
    assert [t.title for t in listed] == ["a", "b"]
    listed.clear()
    assert len(store.list()) == 2


def test_clear_resets_ids() -> None:
    store = TaskStore()
    store.add("a", None)
    store.clear()
    assert store.list() == []
    assert store.add("b", None).id == 1


def test_limit_raises_without_storing() -> None:
    store = TaskStore(limit=2)
    store.add("a", None)
    store.add("b", None)
    with pytest.raises(TaskLimitReachedError, match="Task limit of 2 reached"):
        store.add("c", None)
    assert [t.title for t in store.list()] == ["a", "b"]
