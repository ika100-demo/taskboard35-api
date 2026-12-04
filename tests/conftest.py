"""Shared pytest fixtures."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from taskboard35_api.main import app
from taskboard35_api.tasks import store


@pytest.fixture(autouse=True)
def _clear_task_store() -> None:
    """Start every test with an empty task store and ids from 1."""
    store.task_store.clear()


@pytest.fixture()
def client() -> TestClient:
    """A TestClient for the FastAPI application."""
    return TestClient(app)
