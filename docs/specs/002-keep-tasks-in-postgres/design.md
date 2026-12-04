# Design — 002 Keep tasks in Postgres

## Decisions

- **Driver: psycopg 3 (sync) with `psycopg_pool.NullConnectionPool`.** The handlers stay sync `def` (FastAPI runs them in its thread pool), so a sync driver adds no event-loop plumbing. The null pool opens a fresh connection per request and caps concurrency (`max_size=10`); a failed connect raises in the caller at once, so there is no stale connection to detect and no background reconnect backoff: the first request after the database comes back succeeds (AC-002.6, well inside 10 s). A cluster-local connect costs a few milliseconds, which this API's traffic does not notice. Outlives the feature: ADR to be created as `postgres-persistence` (see report).
- **Timeouts are constants, not env vars** (the system contract fixes them): `connect_timeout=2` s, server `statement_timeout=2000` ms (sent as `options=-c statement_timeout=2000`), pool wait for a free slot `timeout=1.0` s. Worst case with the database down: 1 s wait + 2 s connect, so `503` arrives within 5 s (AC-002.5).
- **`/ready` runs its check on a small executor and waits at most 0.8 s.** libpq and psycopg both raise any `connect_timeout` below 2 s to 2 s, so the 1 s probe bound cannot come from the connect timeout; `Future.result(timeout=0.8)` gives it, and the abandoned check ends by itself within 2 s (AC-002.5). Executor: `ThreadPoolExecutor(max_workers=2)` per `Database`, so a hanging database cannot pile up probe threads.
- **Unavailable = `psycopg.OperationalError` or `psycopg.InterfaceError`** (covers refused/timed-out connects, `PoolTimeout`, `QueryCanceled` from the statement timeout, admin shutdown). The store re-raises them as `TaskStoreUnavailableError`; the routes answer `503 {"detail": "Task store unavailable"}`. Every write runs in one transaction, so a failure stores nothing (AC-002.5).
- **Connection settings:** `DATABASE_URL` when set and non-empty, else an empty conninfo so libpq reads `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` itself. Nothing else is read. The value is read from the environment when the pool is first opened (lazily, on the first request or probe), not at import. That way the module-level `app` imports without a database, the test harness can set `DATABASE_URL` before the first request, and a service started with the database down still starts (`/health` 200, `/ready` 503) and recovers later (AC-002.5, AC-002.6). The URL holds the password, so it is never logged.
- **Schema is created by the service, idempotently, under an advisory lock.** On the first successful connection of each process the service runs `ensure_schema`, which does `SELECT pg_advisory_xact_lock(<SCHEMA_LOCK_KEY>)` and then `CREATE TABLE IF NOT EXISTS` in one transaction. Without the lock, two instances starting at once against an empty database race on the catalog (`pg_type` unique violation) (AC-002.2). A failed attempt leaves the flag unset and is retried on the next request. No migration tool for one table; when the first non-additive change comes, a later spec introduces versioned migrations (in the same ADR).
- **The 1000-task limit holds across instances:** `add` runs `LOCK TABLE task IN EXCLUSIVE MODE` (blocks concurrent writers, not readers), then `SELECT count(*)`, then `INSERT ... RETURNING` in one transaction. Inserts are serialized across all instances, so exactly one of the racing creates at 999 succeeds and the rest get `409` (AC-002.4). A table lock is used rather than an advisory key because the table already exists and the lock needs no magic number.
- **Ids come from `GENERATED ALWAYS AS IDENTITY`.** They are database-wide, survive restarts and increase in commit order because inserts are serialized (AC-002.1, AC-002.3). The limit check runs before `INSERT`, so a `409` uses no sequence value.
- **`due_date` is a `date` column.** Input is already validated as `YYYY-MM-DD`, so `date.isoformat()` on read gives back exactly the string sent.
- **Titles containing U+0000 answer `422`** (`loc` `["body","title"]`, `type` `value_error`): Postgres `text` cannot hold a NUL character, and without this check such a title would answer `500`. No other validation changes; the shared contract rules (`missing`, `string_too_short`, `string_too_long`) are untouched.
- **App factory.** `main.create_app() -> FastAPI` builds an app with its own `Database` and `TaskStore` in `app.state`, and `app = create_app()` stays at module level for uvicorn, the contract check and the existing tests. Two `create_app()` results are two independent instances (own pool, own schema flag), which lets in-process tests run "two instances" and "restart" honestly (AC-002.1 to AC-002.4). The lifespan shutdown closes the pool and the executor.
- **Test database: a throwaway Postgres cluster started by the test session** from the `postgresql` devbox package (`initdb` + `pg_ctl`, TCP on `127.0.0.1` with a free port, Unix sockets off because macOS temp paths exceed the socket path limit, `trust` auth). CI's `devbox run test` already installs devbox packages, so the job needs no service container, and the acceptance criteria run in CI rather than being skipped. When `initdb` is missing the session fails with a message naming `devbox shell`; it does not skip.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard35_api/db.py` | `Database`: lazy `NullConnectionPool` from env, timeouts, `connection()` context manager, `ensure_schema` once per process, `check_ready()`, `close()`; `DatabaseUnavailableError` | new |
| `src/taskboard35_api/tasks/schema.py` | `SCHEMA_SQL`, `SCHEMA_LOCK_KEY`, `ensure_schema(conn)` | new |
| `src/taskboard35_api/tasks/store.py` | `TaskStore` backed by `Database`; `TaskLimitReachedError`, `TaskStoreUnavailableError`; `get_task_store(request)` | changed (in-memory store removed) |
| `src/taskboard35_api/tasks/api.py` | maps `TaskStoreUnavailableError` to `503` | changed |
| `src/taskboard35_api/tasks/schemas.py` | NUL check on `title` | changed |
| `src/taskboard35_api/main.py` | `create_app()`, lifespan, `/ready` via `Database.check_ready()` | changed |
| `tests/conftest.py` | Postgres harness fixtures (see Testing seam) | changed |
| `docs/env-vars.md` | `DATABASE_URL`, `PG*` | changed |

Signatures:

```python
# db.py
class DatabaseUnavailableError(Exception): ...          # wraps OperationalError / InterfaceError

class Database:
    CONNECT_TIMEOUT_S = 2; STATEMENT_TIMEOUT_MS = 2000; POOL_WAIT_S = 1.0; READY_WAIT_S = 0.8; MAX_SIZE = 10
    def __init__(self, ensure_schema: Callable[[psycopg.Connection[Any]], None]) -> None: ...
    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection[Any]]: ...   # opens pool lazily, ensures schema once,
                                                                     # raises DatabaseUnavailableError
    def check_ready(self) -> bool: ...                                # SELECT 1 (+ schema), bounded to READY_WAIT_S
    def close(self) -> None: ...

# tasks/schema.py
SCHEMA_LOCK_KEY: int            # a fixed bigint
def ensure_schema(conn: psycopg.Connection[Any]) -> None: ...   # advisory xact lock + CREATE TABLE IF NOT EXISTS

# tasks/store.py
class TaskLimitReachedError(Exception): ...        # message f"Task limit of {limit} reached"
class TaskStoreUnavailableError(Exception): ...    # message "Task store unavailable"
class TaskStore:
    def __init__(self, db: Database, limit: int = 1000) -> None: ...
    def add(self, title: str, due_date: str | None) -> Task: ...   # TaskLimitReachedError, TaskStoreUnavailableError
    def list(self) -> list[Task]: ...                              # ORDER BY id; TaskStoreUnavailableError
def get_task_store(request: Request) -> TaskStore: ...             # request.app.state.task_store

# main.py
def create_app() -> FastAPI: ...
app: FastAPI                    # = create_app()
```

## Contract

Unchanged from spec 001 except for the `503` answers and the database-backed `/ready`. No authentication. JSON bodies.

`GET /tasks`
- `200` JSON array of `{"id": int, "title": str, "due_date": str | null}`: every task, `ORDER BY id` ascending, no pagination; `due_date` is `YYYY-MM-DD` or `null` (AC-002.1, AC-002.3).
- `503` `{"detail": "Task store unavailable"}` when the database cannot be reached or a statement times out, within 5 s (AC-002.5).

`POST /tasks`, request `{"title": str, "due_date": str | null}` (`due_date` may be absent; other fields ignored)
- `201` `{"id": int, "title": str, "due_date": str | null}`, `title` and `due_date` exactly as sent; `id` greater than every earlier id in the database, across restarts and instances (AC-002.1, AC-002.3).
- `422` FastAPI body `{"detail": [{"type": str, "loc": [...], "msg": str, "input": ...}]}`; `loc` `["body","title"]`, `["body","due_date"]` or `["body"]` as in spec 001. Additionally, a `title` containing U+0000 gives `type` `value_error` with `loc` `["body","title"]`. Nothing is stored.
- `409` `{"detail": "Task limit of 1000 reached"}` when 1000 tasks exist in the database, across all instances; nothing is stored (AC-002.4).
- `503` `{"detail": "Task store unavailable"}` as for `GET`; nothing is stored (AC-002.5).

`GET /ready`
- `200` `{"status": "ready"}` when `SELECT 1` succeeds and the schema exists (created on demand); `503` `{"status": "not ready"}` otherwise; always answers within 1 s (AC-002.2, AC-002.5, AC-002.6).

`GET /health`
- `200` `{"status": "ok"}` while the process runs; never touches the database (AC-002.5).

Recovery: no restart needed; the first request or probe after the database is back connects again (AC-002.6).

Logs (structlog JSON): `task_created` (id), `task_store_unavailable` (warning, `error` = exception class name, never the conninfo), `schema_ensured` (once per process).

## Data

```sql
CREATE TABLE IF NOT EXISTS task (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title      text        NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    due_date   date        NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
```

Created in the database named by `DATABASE_URL` / `PG*`, default schema. The database user needs `CREATE` on that schema (the owner of the system's database has it). No data migration from memory (spec, system A2).

## Testing seam

`tests/conftest.py` (owned by plan t2/t3; acceptance tests rely on it and do not edit it) provides:

| Fixture | Scope | What it gives |
|---|---|---|
| `postgres_server` | session | a running throwaway cluster: `.url(dbname: str = "taskboard_test") -> str`, `.create_database() -> str` (URL of a new empty database), `.stop()` (fast shutdown: connections are then refused), `.start()` |
| `_database_env` | session, autouse | sets `DATABASE_URL` to `postgres_server.url()` for the whole session |
| `_empty_tasks` | function, autouse | before each test: starts the server if a previous test left it stopped, runs `ensure_schema` and `TRUNCATE task RESTART IDENTITY` on the default database, so every test starts empty with ids from 1 |
| `empty_database_url` | function | creates a fresh database without the table, sets `DATABASE_URL` to it with `monkeypatch`, returns the URL (for "empty database" criteria, AC-002.2) |
| `client` | function | `TestClient(app)` for the module-level app (unchanged) |

- **Instances and restarts in-process:** `with TestClient(create_app()) as c:` is one instance. Two of them at once are two instances (AC-002.2 to AC-002.4). Leaving the block and building a new one is a restart (AC-002.1). Because `DATABASE_URL` is read lazily, set it before the first request of that app.
- **Outage:** `postgres_server.stop()`, assert the `503`s and the timings, then `postgres_server.start()` and assert recovery (AC-002.5, AC-002.6). The autouse fixture restarts a stopped server for the next test.
- **Pre-filling:** tests may insert rows directly, e.g. `INSERT INTO task (title) SELECT 't' || g FROM generate_series(1, 999) g` with psycopg on `postgres_server.url()` (AC-002.4).
- **Spec 001 tests:** `tests/test_tasks.py` drops `test_fresh_service_lists_no_tasks` (AC-001.6 is superseded by AC-002.1) and its `_fresh_store` fixture (the module-level `task_store` no longer exists; `_empty_tasks` takes its place). That file is acceptance tests, so the testers change it, not the coders.
- **Smoke (AC-002.7):** against the deployed base URL, create `smoke-<uuid>`, then `GET /tasks` 10 times and find it each time; `@pytest.mark.smoke` + `@pytest.mark.writes`.
