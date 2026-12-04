---
spec_id: 002-keep-tasks-in-postgres
shape: service-python
spec_hash: 9844413ad5fb
summary: Tasks stored in the system's Postgres (psycopg 3, null pool), 503 on outage, DB-backed readiness, cross-instance limit
tasks:
  - id: t1
    title: Add the psycopg and psycopg-pool dependencies
    files: [pyproject.toml, uv.lock]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Add the postgresql devbox package
    files: [devbox.json, devbox.lock]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Add the Database layer, the task schema and the Postgres test harness
    files: [src/taskboard35_api/db.py, src/taskboard35_api/tasks/schema.py, tests/conftest.py, tests/test_db.py, docs/env-vars.md]
    covers: [AC-002.2, AC-002.5, AC-002.6]
    parallel_safe: true
    depends_on: [t1, t4]
    done: true
  - id: t3
    title: Back the task store with Postgres and wire it into the app factory and readiness
    files: [src/taskboard35_api/tasks/store.py, src/taskboard35_api/tasks/api.py, src/taskboard35_api/tasks/schemas.py, src/taskboard35_api/tasks/__init__.py, src/taskboard35_api/main.py, tests/conftest.py, tests/test_task_store.py]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5, AC-002.6, AC-002.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
human_steps:
  - Amend spec 001 to remove its non-goal "Persistent storage (a database)", as spec 002 asks (/component:spec --amend 001 ...)
---

# Plan — 002 Keep tasks in Postgres

Four tasks: two manifest tasks (t1, t4) first, then in sequence then the database layer with the test harness (all existing tests still pass on the in-memory store), then switching the store, routes and readiness to it. Contract, signatures, timeouts and fixtures: [design.md](design.md). The postgres resource and 2 replicas in dev are wired by the gitops part of the system plan, so this plan has no gitops task.

## t1 — Add the psycopg and psycopg-pool dependencies

**Files:** pyproject.toml, uv.lock
**Covers:** none (manifests only)
**Goal:** make the driver available to the app.

**Implementation notes:**
- `pyproject.toml` `dependencies`: add `psycopg[binary]>=3.2` and `psycopg-pool>=3.2`; regenerate `uv.lock` (`devbox run -- uv lock`; never `uv add`/`pip` directly).
- `devbox run audit` must stay clean.

**Done when:** `devbox run ci` is green with the unchanged code.

## t4 — Add the postgresql devbox package

**Files:** devbox.json, devbox.lock
**Covers:** none (manifests only)
**Goal:** make Postgres server binaries available to the test session, locally and in CI.

**Implementation notes:**
- `devbox.json` `packages`: add `postgresql@16` (provides `initdb`, `pg_ctl`, `postgres`); refresh `devbox.lock` via devbox. Do not touch the template's recipes.

**Done when:** `initdb --version` runs inside `devbox shell` and `devbox run ci` is green.

## t2 — Add the Database layer, the task schema and the Postgres test harness

**Files:** src/taskboard35_api/db.py, src/taskboard35_api/tasks/schema.py, tests/conftest.py, tests/test_db.py, docs/env-vars.md
**Covers:** AC-002.2, AC-002.5, AC-002.6 (the parts in the database layer: concurrent schema creation, timeouts, bounded readiness check, reconnect)
**Goal:** a `Database` that connects lazily from the environment, creates the schema safely once per process, maps outages to one error and answers a readiness check within 1 s, plus the throwaway-Postgres fixtures every later test uses.

**Implementation notes:**
- `db.py`: `Database` and `DatabaseUnavailableError` exactly as in design.md. `NullConnectionPool(conninfo, kwargs={"connect_timeout": 2, "options": "-c statement_timeout=2000", "application_name": "taskboard35-api"}, max_size=10, timeout=1.0, open=False)`, created and opened on first `connection()` under a `threading.Lock`; conninfo = `os.environ.get("DATABASE_URL") or ""` read at that moment.
- `connection()`: wrap `psycopg.OperationalError` and `psycopg.InterfaceError` into `DatabaseUnavailableError`; on first success per instance call the injected `ensure_schema(conn)` and set the flag only when it committed.
- `check_ready()`: submit `SELECT 1` (through `connection()`, so the schema is ensured too) to a `ThreadPoolExecutor(max_workers=2)`; `future.result(timeout=0.8)`; `False` on timeout or `DatabaseUnavailableError`.
- `close()`: close the pool if opened, `executor.shutdown(wait=False)`.
- Never log the conninfo; log `schema_ensured` once and `database_unavailable` (warning, exception class name).
- `tasks/schema.py`: `SCHEMA_LOCK_KEY` constant, `SCHEMA_SQL` (table `task` from design.md), `ensure_schema(conn)` = one transaction `pg_advisory_xact_lock` then `CREATE TABLE IF NOT EXISTS`.
- `tests/conftest.py`: add `postgres_server` (session; `initdb -U postgres -A trust -E UTF8` into a tmp dir, `pg_ctl -w start` with `-c listen_addresses=127.0.0.1 -c port=<free> -c unix_socket_directories=''`, creates `taskboard_test`, `pg_ctl -m fast stop` at the end; `.url()`, `.create_database()`, `.stop()`, `.start()`; fail with a clear message when `initdb` is not on PATH), `_database_env` (session autouse), `_empty_tasks` (function autouse: start server if stopped, `ensure_schema`, `TRUNCATE task RESTART IDENTITY`), `empty_database_url`. Keep the existing `_clear_task_store` and `client` fixtures unchanged (t3 removes the first).
- `tests/test_db.py`: unit tests: lazy env read, schema created once and concurrently by two `Database`s on an `empty_database_url` without error, `DatabaseUnavailableError` and `check_ready() is False` within 1 s while `postgres_server` is stopped, `True` again after `start()`.
- `docs/env-vars.md`: a "Database" section with `DATABASE_URL` (preferred) and `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` (used when `DATABASE_URL` is unset), all set by the platform for `uses: [postgres]`.

**Done when:** `tests/test_db.py` passes, all previously passing tests still pass, and `devbox run ci` is green.

## t3 — Back the task store with Postgres and wire it into the app factory and readiness

**Files:** src/taskboard35_api/tasks/store.py, src/taskboard35_api/tasks/api.py, src/taskboard35_api/tasks/schemas.py, src/taskboard35_api/tasks/__init__.py, src/taskboard35_api/main.py, tests/conftest.py, tests/test_task_store.py
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5, AC-002.6, AC-002.7
**Goal:** tasks live in Postgres: they survive restarts, every instance sees the same tasks and the same limit, outages answer `503` and recover without a restart, and `/ready` reflects the database.

**Implementation notes:**
- `store.py`: replace the in-memory store with `TaskStore(db, limit=1000)`. `add`: one transaction `LOCK TABLE task IN EXCLUSIVE MODE`; `SELECT count(*)`; at limit raise `TaskLimitReachedError(limit)`; else `INSERT ... RETURNING id, title, due_date`. `list`: `SELECT id, title, due_date FROM task ORDER BY id`. Convert `due_date` with `date.fromisoformat` in, `.isoformat()` out. Wrap `DatabaseUnavailableError` into `TaskStoreUnavailableError("Task store unavailable")`. Remove `task_store`, `clear()` and the lock; `get_task_store(request)` returns `request.app.state.task_store`.
- `api.py`: catch `TaskStoreUnavailableError` in both routes into `HTTPException(503, "Task store unavailable")`; keep the `409` mapping and the `task_created` log.
- `schemas.py`: extend the title validator to reject `"\x00" in value` (`ValueError`, so `type` is `value_error`, `loc` `["body","title"]`); nothing else changes.
- `main.py`: `create_app()` builds `FastAPI` with a lifespan that calls `db.close()` on shutdown, sets `app.state.database = Database(ensure_schema)` and `app.state.task_store = TaskStore(app.state.database)`, adds the metrics middleware, tasks router, instrumentation and the existing routes; `/ready` returns `200 {"status":"ready"}` when `check_ready()` else `JSONResponse(503, {"status":"not ready"})`; `/health` unchanged. Logging/tracing setup stays at module import, then `app = create_app()`.
- `tasks/__init__.py`: docstring only (no longer "in memory").
- `tests/conftest.py`: remove the `_clear_task_store` fixture (the `_empty_tasks` fixture from t2 replaces it).
- `tests/test_task_store.py`: rewrite as unit tests of the Postgres `TaskStore` on the harness (ids increase, order, limit raises without storing, ids continue after a new `TaskStore` on the same database, unavailable maps to `TaskStoreUnavailableError`).
- The coverage gate must hold; mypy strict must pass.

**Done when:** the acceptance tests for AC-002.1 to AC-002.6 and the spec 001 acceptance tests (as updated by the testers, see design.md "Testing seam") pass in-process, the contract check passes, `tests/test_task_store.py` passes, and `devbox run ci` is green. AC-002.7 is checked by the smoke test after deploy to dev.
