"""Unit tests of the Database layer on the throwaway Postgres."""

from __future__ import annotations

import threading
import time

import psycopg
import pytest

from taskboard35_api.db import Database, DatabaseUnavailableError
from taskboard35_api.tasks.schema import ensure_schema
from tests.conftest import PostgresServer


def test_database_url_is_read_lazily(
    empty_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")
    db = Database(ensure_schema)
    monkeypatch.setenv("DATABASE_URL", empty_database_url)
    try:
        with db.connection() as conn:
            row = conn.execute("SELECT current_database()").fetchone()
        assert row is not None
        assert empty_database_url.endswith("/" + row[0])
    finally:
        db.close()


def test_schema_created_once_per_instance(empty_database_url: str) -> None:
    calls: list[int] = []

    def counting(conn: psycopg.Connection[object]) -> None:
        calls.append(1)
        ensure_schema(conn)

    db = Database(counting)
    try:
        for _ in range(3):
            with db.connection() as conn:
                conn.execute("SELECT count(*) FROM task")
    finally:
        db.close()
    assert len(calls) == 1


def test_schema_created_concurrently_by_two_databases(empty_database_url: str) -> None:
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def run() -> None:
        db = Database(ensure_schema)
        try:
            barrier.wait()
            with db.connection() as conn:
                conn.execute("SELECT count(*) FROM task")
        except BaseException as exc:
            errors.append(exc)
        finally:
            db.close()

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


def test_outage_raises_unavailable_and_readiness_recovers(
    postgres_server: PostgresServer,
) -> None:
    db = Database(ensure_schema)
    try:
        assert db.check_ready() is True
        postgres_server.stop()

        start = time.monotonic()
        assert db.check_ready() is False
        assert time.monotonic() - start < 1.0

        with pytest.raises(DatabaseUnavailableError), db.connection():
            pass

        postgres_server.start()
        assert db.check_ready() is True
    finally:
        postgres_server.start()
        db.close()
