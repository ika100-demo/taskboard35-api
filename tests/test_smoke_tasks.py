"""Smoke tests for spec 001 (AC-001.1, AC-001.2, AC-001.3): base URL only, own data only."""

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
def test_smoke_create_task_with_due_date(smoke_base_url: str) -> None:  # AC-001.1
    title = f"smoke-{uuid.uuid4()}"
    status, body = _request(smoke_base_url, "POST", {"title": title, "due_date": "2026-12-24"})
    assert status == 201
    assert isinstance(body["id"], int) and body["id"] > 0
    assert body["title"] == title
    assert body["due_date"] == "2026-12-24"


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_create_task_without_due_date(smoke_base_url: str) -> None:  # AC-001.2
    title = f"smoke-{uuid.uuid4()}"
    status, body = _request(smoke_base_url, "POST", {"title": title})
    assert status == 201
    assert body["title"] == title
    assert body["due_date"] is None


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_created_tasks_are_listed_in_order(smoke_base_url: str) -> None:  # AC-001.3
    created = []
    for _ in range(2):
        status, body = _request(smoke_base_url, "POST", {"title": f"smoke-{uuid.uuid4()}"})
        assert status == 201
        created.append(body)
    assert created[1]["id"] > created[0]["id"]
    status, listed = _request(smoke_base_url, "GET")
    assert status == 200
    positions = [listed.index(task) for task in created]
    assert positions == sorted(positions)


@pytest.mark.smoke
def test_smoke_list_tasks_read_only(smoke_base_url: str) -> None:  # AC-001.3
    status, listed = _request(smoke_base_url, "GET")
    assert status == 200
    assert isinstance(listed, list)
    for task in listed:
        assert set(task) == {"id", "title", "due_date"}
    ids = [task["id"] for task in listed]
    assert ids == sorted(ids)
