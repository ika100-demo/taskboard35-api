"""Shared pytest fixtures."""

from __future__ import annotations

import shutil
import socket
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from taskboard35_api.main import app
from taskboard35_api.tasks import store
from taskboard35_api.tasks.schema import ensure_schema


class PostgresServer:
    """A throwaway Postgres cluster on 127.0.0.1 (trust auth, no unix socket)."""

    def __init__(self, data_dir: Path, port: int) -> None:
        self.data_dir = data_dir
        self.port = port
        self.running = False

    def url(self, dbname: str = "taskboard_test") -> str:
        return f"postgresql://postgres@127.0.0.1:{self.port}/{dbname}"

    def start(self) -> None:
        if self.running:
            return
        subprocess.run(
            [
                "pg_ctl",
                "-w",
                "-D",
                str(self.data_dir),
                "-l",
                str(self.data_dir / "server.log"),
                "-o",
                f"-c listen_addresses=127.0.0.1 -c port={self.port} -c unix_socket_directories=''",
                "start",
            ],
            check=True,
            capture_output=True,
        )
        self.running = True

    def stop(self) -> None:
        if not self.running:
            return
        subprocess.run(
            ["pg_ctl", "-w", "-D", str(self.data_dir), "-m", "fast", "stop"],
            check=True,
            capture_output=True,
        )
        self.running = False

    def create_database(self) -> str:
        """Create a new empty database and return its URL."""
        name = f"test_{uuid.uuid4().hex[:12]}"
        with psycopg.connect(self.url("postgres"), autocommit=True) as conn:
            conn.execute(f'CREATE DATABASE "{name}"')  # type: ignore[arg-type]
        return self.url(name)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@pytest.fixture(scope="session")
def postgres_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[PostgresServer]:
    """A running throwaway Postgres cluster with database taskboard_test."""
    if shutil.which("initdb") is None or shutil.which("pg_ctl") is None:
        pytest.fail(
            "initdb/pg_ctl not found on PATH: run the tests inside `devbox shell` "
            "or through `devbox run test` (the postgresql package provides them)",
            pytrace=False,
        )
    data_dir = tmp_path_factory.mktemp("pgdata")
    subprocess.run(
        ["initdb", "-D", str(data_dir), "-U", "postgres", "-A", "trust", "-E", "UTF8"],
        check=True,
        capture_output=True,
    )
    server = PostgresServer(data_dir, _free_port())
    server.start()
    try:
        with psycopg.connect(server.url("postgres"), autocommit=True) as conn:
            conn.execute("CREATE DATABASE taskboard_test")
        yield server
    finally:
        server.stop()


@pytest.fixture(scope="session", autouse=True)
def _database_env(postgres_server: PostgresServer) -> Iterator[None]:
    """Point DATABASE_URL at the test database for the whole session."""
    patch = pytest.MonkeyPatch()
    patch.setenv("DATABASE_URL", postgres_server.url())
    yield
    patch.undo()


@pytest.fixture(autouse=True)
def _empty_tasks(postgres_server: PostgresServer, _database_env: None) -> None:
    """Start every test with an empty task table and ids from 1."""
    postgres_server.start()
    with psycopg.connect(postgres_server.url()) as conn:
        ensure_schema(conn)
        conn.execute("TRUNCATE task RESTART IDENTITY")


@pytest.fixture()
def empty_database_url(postgres_server: PostgresServer, monkeypatch: pytest.MonkeyPatch) -> str:
    """A fresh database without the task table; DATABASE_URL points at it."""
    url = postgres_server.create_database()
    monkeypatch.setenv("DATABASE_URL", url)
    return url


@pytest.fixture(autouse=True)
def _clear_task_store() -> None:
    """Start every test with an empty task store and ids from 1."""
    store.task_store.clear()


@pytest.fixture()
def client() -> TestClient:
    """A TestClient for the FastAPI application."""
    return TestClient(app)
