"""Smoke tests for spec 002 (AC-002.7): base URL only, own data only."""

from __future__ import annotations

import json
import urllib.request
import uuid

import pytest


def _request(base: str, method: str, body: dict | None = None) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base + "/tasks",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return response.status, json.load(response)


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_created_task_is_listed_on_every_replica(smoke_base_url: str) -> None:  # AC-002.7
    title = f"smoke-{uuid.uuid4()}"
    status, created = _request(smoke_base_url, "POST", {"title": title})
    assert status == 201
    for _ in range(10):
        status, listed = _request(smoke_base_url, "GET")
        assert status == 200
        assert created in listed


@pytest.mark.smoke
def test_smoke_list_stable_across_replicas(smoke_base_url: str) -> None:
    """Read-only companion check; not a criterion test.

    With one shared store every replica answers with the same tasks, so reads in a row
    return the identical list (nothing is added by this test, and only a concurrent writer
    may append). Separate in-memory replicas would answer with differing lists.
    """
    snapshots: list[list[dict]] = []
    for _ in range(20):
        status, listed = _request(smoke_base_url, "GET")
        assert status == 200
        assert isinstance(listed, list)
        ids = [task["id"] for task in listed]
        assert all(isinstance(i, int) for i in ids)
        assert ids == sorted(set(ids)), "ids must be unique and ascending"
        for task in listed:
            assert set(task) == {"id", "title", "due_date"}
            assert isinstance(task["title"], str)
            assert task["due_date"] is None or isinstance(task["due_date"], str)
        snapshots.append(listed)
    # Later reads only ever contain the earlier tasks (a shared store never loses any).
    first_ids = {task["id"] for task in snapshots[0]}
    for later in snapshots[1:]:
        assert first_ids <= {task["id"] for task in later}
    # Replicas agree: the oldest tasks are identical in every response.
    for later in snapshots[1:]:
        assert later[: len(snapshots[0])] == snapshots[0]


@pytest.mark.smoke
def test_smoke_ready_reports_database_check(smoke_base_url: str) -> None:
    """Read-only companion check: /ready is backed by the database check; not a criterion test."""
    with urllib.request.urlopen(smoke_base_url + "/ready", timeout=10) as response:
        assert response.status == 200
        assert json.load(response) == {"status": "ready"}
