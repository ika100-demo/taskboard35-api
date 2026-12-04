"""Acceptance tests for spec 002: keep tasks in Postgres (AC-002.1 to AC-002.6).

An instance is ``TestClient(create_app())`` used as a context manager; a restart is a new instance.
The Postgres harness fixtures come from tests/conftest.py (see design.md, "Testing seam").
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

LIMIT_DETAIL = {"detail": "Task limit of 1000 reached"}
UNAVAILABLE = {"detail": "Task store unavailable"}


def _harness(request: pytest.FixtureRequest, name: str) -> Any:
    """Return the harness fixture ``name``; fail (not error) while it is missing."""
    try:
        return request.getfixturevalue(name)
    except pytest.FixtureLookupError:
        pytest.fail(f"Postgres test harness ({name}) missing: add it to tests/conftest.py")


def _create_app() -> Any:
    from taskboard35_api.main import create_app

    return create_app()


def test_restart_keeps_tasks_and_ids_grow(request: pytest.FixtureRequest) -> None:  # AC-002.1
    _harness(request, "postgres_server")
    created = []
    with TestClient(_create_app()) as first:
        for title, due in [("a", "2026-01-01"), ("b", None), ("c", "2025-05-05")]:
            response = first.post("/tasks", json={"title": title, "due_date": due})
            assert response.status_code == 201
            created.append(response.json())

    with TestClient(_create_app()) as second:
        listed = second.get("/tasks")
        assert listed.status_code == 200
        assert listed.json() == created
        assert [t["id"] for t in listed.json()] == sorted(t["id"] for t in created)

        nxt = second.post("/tasks", json={"title": "after restart"})
        assert nxt.status_code == 201
        assert nxt.json()["id"] > max(t["id"] for t in created)


def test_two_instances_start_together_on_empty_database(  # AC-002.2
    request: pytest.FixtureRequest,
) -> None:
    _harness(request, "empty_database_url")
    apps = [_create_app(), _create_app()]
    clients = [TestClient(app) for app in apps]

    entered: list[TestClient] = []

    def start_and_probe(client: TestClient) -> tuple[int, Any, int, Any]:
        client.__enter__()
        entered.append(client)
        # First request is the slow one (pool, schema, advisory lock): no tight cap on it.
        listed = client.get("/tasks")
        ready = client.get("/ready")
        deadline = time.monotonic() + 5
        while ready.status_code != 200 and time.monotonic() < deadline:
            time.sleep(0.2)
            ready = client.get("/ready")
        return ready.status_code, ready.json(), listed.status_code, listed.json()

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(start_and_probe, clients))
    finally:
        # Only exit clients whose __enter__ succeeded, so a startup error is not hidden.
        for client in entered:
            client.__exit__(None, None, None)

    for ready_status, ready_body, list_status, list_body in results:
        assert ready_status == 200
        assert ready_body == {"status": "ready"}
        assert list_status == 200
        assert list_body == []


def test_task_created_on_one_instance_is_listed_by_both(  # AC-002.3
    request: pytest.FixtureRequest,
) -> None:
    _harness(request, "postgres_server")
    with TestClient(_create_app()) as a, TestClient(_create_app()) as b:
        created = a.post("/tasks", json={"title": "shared", "due_date": "2026-12-24"})
        assert created.status_code == 201
        task = created.json()
        for client in (a, b, b, a, b, a):
            listed = client.get("/tasks")
            assert listed.status_code == 200
            assert task in listed.json()

        other = b.post("/tasks", json={"title": "from b"})
        assert other.status_code == 201
        assert other.json()["id"] > task["id"]
        for client in (a, b):
            assert client.get("/tasks").json() == [task, other.json()]


def test_concurrent_creates_at_999_allow_one(request: pytest.FixtureRequest) -> None:  # AC-002.4
    postgres_server = _harness(request, "postgres_server")
    with psycopg.connect(postgres_server.url(), autocommit=True) as conn:
        conn.execute("INSERT INTO task (title) SELECT 't' || g FROM generate_series(1, 999) g")

    with TestClient(_create_app()) as a, TestClient(_create_app()) as b:
        clients = [a, b] * 4

        def create(indexed: tuple[int, TestClient]) -> tuple[int, Any]:
            i, client = indexed
            response = client.post("/tasks", json={"title": f"race-{i}"})
            return response.status_code, response.json()

        with ThreadPoolExecutor(max_workers=len(clients)) as pool:
            results = list(pool.map(create, list(enumerate(clients))))

        statuses = sorted(status for status, _ in results)
        assert statuses == [201] + [409] * (len(clients) - 1)
        for status, body in results:
            if status == 409:
                assert body == LIMIT_DETAIL

        for client in (a, b):
            listed = client.get("/tasks")
            assert listed.status_code == 200
            assert len(listed.json()) == 1000


def _timed(call: Callable[[], Any]) -> tuple[Any, float]:
    start = time.monotonic()
    response = call()
    return response, time.monotonic() - start


def test_database_down_answers_503_quickly(request: pytest.FixtureRequest) -> None:  # AC-002.5
    postgres_server = _harness(request, "postgres_server")
    with TestClient(_create_app()) as client:
        assert client.post("/tasks", json={"title": "before outage"}).status_code == 201
        postgres_server.stop()
        try:
            listed, took = _timed(lambda: client.get("/tasks"))
            assert listed.status_code == 503
            assert listed.json() == UNAVAILABLE
            assert took < 5

            created, took = _timed(lambda: client.post("/tasks", json={"title": "during outage"}))
            assert created.status_code == 503
            assert created.json() == UNAVAILABLE
            assert took < 5

            ready, took = _timed(lambda: client.get("/ready"))
            assert ready.status_code == 503
            assert ready.json() == {"status": "not ready"}
            assert took < 1

            health = client.get("/health")
            assert health.status_code == 200
            assert health.json() == {"status": "ok"}
        finally:
            postgres_server.start()

    with psycopg.connect(postgres_server.url()) as conn:
        titles = [row[0] for row in conn.execute("SELECT title FROM task ORDER BY id")]
    assert titles == ["before outage"]


def test_service_recovers_when_database_returns(request: pytest.FixtureRequest) -> None:  # AC-002.6
    postgres_server = _harness(request, "postgres_server")
    with TestClient(_create_app()) as client:
        assert client.get("/tasks").status_code == 200
        postgres_server.stop()
        try:
            assert client.get("/tasks").status_code == 503
            assert client.get("/ready").status_code == 503
        finally:
            postgres_server.start()
        started_at = time.monotonic()

        deadline = started_at + 10
        listed = client.get("/tasks")
        created = client.post("/tasks", json={"title": "after outage"})
        ready = client.get("/ready")
        while (listed.status_code, created.status_code, ready.status_code) != (
            200,
            201,
            200,
        ) and time.monotonic() < deadline:
            time.sleep(0.5)
            listed = client.get("/tasks")
            created = client.post("/tasks", json={"title": "after outage"})
            ready = client.get("/ready")
        recovered_after = time.monotonic() - started_at

        assert listed.status_code == 200
        assert created.status_code == 201
        assert ready.status_code == 200
        assert recovered_after < 10
        assert ready.json() == {"status": "ready"}
        assert created.json() in client.get("/tasks").json()
