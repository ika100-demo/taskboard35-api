# Design — 001 Create and list tasks in memory

## Decisions

- Tasks live in one process-wide `TaskStore` (a list plus an id counter behind a `threading.Lock`), handed to the routes through the FastAPI dependency `get_task_store`. The lock is needed because FastAPI runs sync endpoints in a thread pool; the dependency gives tests a seam to swap or clear the store (AC-001.6, AC-001.7). Feature-local (a database replaces it in a later spec), so no ADR.
- Validation uses the framework's standard `422` body (FastAPI `{"detail": [...]}`), so the error format matches every other endpoint (A5, AC-001.4, AC-001.5).
- `due_date` is validated as a string, not as a pydantic `date`: pydantic's lax `date` accepts Unix timestamps and some datetime strings, and Python's `date.fromisoformat` accepts `20261224`; the spec allows only `YYYY-MM-DD` (AC-001.5). Check: regex `^\d{4}-\d{2}-\d{2}$`, then `date.fromisoformat` to reject impossible dates; the value is stored and returned exactly as sent.
- `title` is a strict string (no coercion from numbers), length 1..200, must contain a non-whitespace character, stored unchanged (A4, AC-001.4).
- The limit of 1000 is a constructor argument of `TaskStore` (default 1000), not an environment variable: the spec fixes the number, and a constant needs no gitops wiring. The check and the insert happen under the same lock, so concurrent creates cannot exceed it (AC-001.7).
- Unknown body fields are ignored (pydantic default `extra="ignore"`) (A8).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard35_api/tasks/__init__.py` | package; re-exports `router` | new |
| `src/taskboard35_api/tasks/schemas.py` | `TaskCreate` (request), `Task` (response) pydantic models with the validators | new |
| `src/taskboard35_api/tasks/store.py` | `TaskStore`, `TaskLimitReachedError`, module instance `task_store`, dependency `get_task_store()` | new |
| `src/taskboard35_api/tasks/api.py` | `APIRouter` with `POST /tasks`, `GET /tasks`; maps `TaskLimitReachedError` to `409` | new |
| `src/taskboard35_api/main.py` | `app.include_router(tasks.router)` | changed |
| `tests/conftest.py` | autouse fixture that clears `task_store` before each test | changed |

Signatures:

```python
class TaskCreate(BaseModel):          # request body
    title: StrictStr                  # 1..200 chars, not whitespace-only
    due_date: StrictStr | None = None # YYYY-MM-DD, a real calendar date

class Task(BaseModel):                # response item
    id: int
    title: str
    due_date: str | None

class TaskLimitReachedError(Exception): ...

class TaskStore:
    def __init__(self, limit: int = 1000) -> None: ...
    def add(self, title: str, due_date: str | None) -> Task: ...   # raises TaskLimitReachedError
    def list(self) -> list[Task]: ...                              # copy, creation order
    def clear(self) -> None: ...                                   # empties list, resets id counter to 1

task_store: TaskStore
def get_task_store() -> TaskStore: ...                             # returns task_store
```

## Contract

No authentication on either endpoint (non-goal).

`POST /tasks`, body `application/json`:

```json
{"title": "Buy milk", "due_date": "2026-12-24"}
```

- `title` (required): JSON string, 1 to 200 characters, at least one non-whitespace character; stored and returned unchanged.
- `due_date` (optional): JSON string `YYYY-MM-DD` that is a real calendar date (past dates allowed), or `null`, or absent.
- Other fields are ignored.

Responses:

- `201` `{"id": int, "title": str, "due_date": str | null}`. `id` starts at 1 in a fresh process and increases by 1 per created task (AC-001.1, AC-001.2, AC-001.3).
- `422` FastAPI validation body; each error's `loc` ends with the offending field (AC-001.4, AC-001.5):
  ```json
  {"detail": [{"type": "...", "loc": ["body", "title"], "msg": "...", "input": "..."}]}
  ```
  `loc` is `["body", "title"]` or `["body", "due_date"]`. A body that is not a JSON object answers `422` with `loc` `["body"]`. No task is stored on any `422`.
- `409` `{"detail": "Task limit of 1000 reached"}` when 1000 tasks exist (AC-001.7). Nothing is stored.

`GET /tasks`:

- `200` JSON array of `{"id": int, "title": str, "due_date": str | null}`, oldest first, all tasks, no pagination (AC-001.3); `[]` in a fresh process (AC-001.6).

## Data

In memory only: `list[Task]` plus `next_id: int`, per process, lost on restart (AC-001.6). Each replica has its own tasks (non-goal).

## Testing seam

- `tests/conftest.py` gets an autouse fixture that calls `task_store.clear()` before each test, so every in-process test starts with an empty store and ids from 1. Acceptance tests rely on it and do not edit `conftest.py`.
- AC-001.7 may be tested either by posting 1000 tasks through the `client`, or by `app.dependency_overrides[get_task_store] = lambda: TaskStore(limit=...)` with a pre-filled store; both observe the same HTTP contract. The message names the configured limit (`f"Task limit of {limit} reached"`).
- Smoke tests against a deployed instance cannot assume an empty store; they assert on the tasks they created (ids increasing, present in `GET /tasks`), never on the list being `[]`.
