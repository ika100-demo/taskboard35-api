"""Schema of the task table and its idempotent creation."""

from __future__ import annotations

from typing import Any

import psycopg

# Fixed bigint key of the advisory lock that serializes schema creation.
SCHEMA_LOCK_KEY: int = 7_002_002_001

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS task (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title      text        NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    due_date   date        NULL,
    created_at timestamptz NOT NULL DEFAULT now()
)
"""


def ensure_schema(conn: psycopg.Connection[Any]) -> None:
    """Create the task table if missing; safe against concurrent callers."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK_KEY,))
        conn.execute(SCHEMA_SQL)
