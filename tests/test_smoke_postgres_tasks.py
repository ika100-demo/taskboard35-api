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
    """Read-only companion check; not a criterion test."""
    for _ in range(10):
        status, listed = _request(smoke_base_url, "GET")
        assert status == 200
        assert isinstance(listed, list)
        ids = [task["id"] for task in listed]
        assert ids == sorted(ids)
