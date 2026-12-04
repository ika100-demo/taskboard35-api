"""Acceptance tests for spec 001: create and list tasks in memory."""

from __future__ import annotations

import importlib
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _fresh_store() -> Iterator[None]:
    """Start each test with an empty store when the store exists (the feature builds it)."""
    try:
        store = importlib.import_module("taskboard35_api.tasks.store")
    except ModuleNotFoundError:
        yield
        return
    store.task_store.clear()
    yield
    store.task_store.clear()


def _ids(tasks: list[dict]) -> list[int]:
    return [t["id"] for t in tasks]


def test_create_task_with_due_date(client: TestClient) -> None:  # AC-001.1
    response = client.post("/tasks", json={"title": "Buy milk", "due_date": "2026-12-24"})
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "title", "due_date"}
    assert isinstance(body["id"], int)
    assert not isinstance(body["id"], bool)
    assert body["id"] > 0
    assert body["title"] == "Buy milk"
    assert body["due_date"] == "2026-12-24"


def test_unknown_fields_are_ignored(client: TestClient) -> None:  # AC-001.1
    response = client.post("/tasks", json={"title": "Buy milk", "extra": 1})
    assert response.status_code == 201
    assert "extra" not in response.json()


@pytest.mark.parametrize(
    "payload",
    [{"title": "Call Anna"}, {"title": "Call Anna", "due_date": None}],
)
def test_create_task_without_due_date(client: TestClient, payload: dict) -> None:  # AC-001.2
    response = client.post("/tasks", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Call Anna"
    assert body["due_date"] is None


def test_list_returns_created_tasks_in_order(client: TestClient) -> None:  # AC-001.3
    created = []
    for title, due in [("a", "2026-01-01"), ("b", None), ("c", "2025-05-05")]:
        response = client.post("/tasks", json={"title": title, "due_date": due})
        assert response.status_code == 201
        created.append(response.json())
    ids = _ids(created)
    assert ids == sorted(ids)
    assert len(set(ids)) == 3

    response = client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == created


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"title": None},
        {"title": 123},
        {"title": ["x"]},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
    ],
)
def test_invalid_title_rejected(client: TestClient, payload: dict) -> None:  # AC-001.4
    response = client.post("/tasks", json=payload)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any(err["loc"][-1] == "title" for err in detail)
    after = client.get("/tasks")
    assert after.status_code == 200
    assert after.json() == []


def test_title_of_200_characters_accepted(client: TestClient) -> None:  # AC-001.4
    title = "x" * 200
    response = client.post("/tasks", json={"title": title})
    assert response.status_code == 201
    assert response.json()["title"] == title


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"title": "x", "due_date": "24.12.2026"}, "due_date"),
        ({"title": "x", "due_date": "2026-02-30"}, "due_date"),
        ({"title": "x", "due_date": "2026-12-24T10:00:00"}, "due_date"),
        ({"title": "x", "due_date": 20261224}, "due_date"),
        ({"title": "x", "due_date": True}, "due_date"),
        (["not", "an", "object"], None),
    ],
)
def test_invalid_due_date_rejected(  # AC-001.5
    client: TestClient, payload: object, field: str | None
) -> None:
    response = client.post("/tasks", json=payload)
    assert response.status_code == 422
    detail = response.json()["detail"]
    if field is None:
        assert any(err["loc"] == ["body"] for err in detail)
    else:
        assert any(err["loc"][-1] == field for err in detail)
    after = client.get("/tasks")
    assert after.status_code == 200
    assert after.json() == []


def test_fresh_service_lists_no_tasks(client: TestClient) -> None:  # AC-001.6
    response = client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == []

    created = client.post("/tasks", json={"title": "before restart"})
    assert created.status_code == 201
    assert len(client.get("/tasks").json()) == 1

    # Simulate a restart: a fresh store module instance, as in a new process.
    store = importlib.import_module("taskboard35_api.tasks.store")
    importlib.reload(store)
    after = client.get("/tasks")
    assert after.status_code == 200
    assert after.json() == []


def test_task_limit_of_1000(client: TestClient) -> None:  # AC-001.7
    for i in range(1000):
        response = client.post("/tasks", json={"title": f"t{i}"})
        assert response.status_code == 201
    response = client.post("/tasks", json={"title": "one too many"})
    assert response.status_code == 409
    assert response.json() == {"detail": "Task limit of 1000 reached"}
    listed = client.get("/tasks")
    assert listed.status_code == 200
    assert len(listed.json()) == 1000
