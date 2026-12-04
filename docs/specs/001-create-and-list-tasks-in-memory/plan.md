---
spec_id: 001-create-and-list-tasks-in-memory
shape: service-python
spec_hash: eb58e4266e27
summary: In-memory task store with POST /tasks and GET /tasks, strict validation and a 1000-task limit
tasks:
  - id: t1
    title: Add in-memory tasks API (schemas, store, router) and wire it into the app
    files: [src/taskboard35_api/tasks/__init__.py, src/taskboard35_api/tasks/schemas.py, src/taskboard35_api/tasks/store.py, src/taskboard35_api/tasks/api.py, src/taskboard35_api/main.py, tests/conftest.py, tests/test_task_store.py]
    covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 001 Create and list tasks in memory

One task: every criterion is observed through the HTTP endpoints, so the store, the schemas and the router only make checks pass together. Contract and signatures: [design.md](design.md).

## t1 — Add in-memory tasks API (schemas, store, router) and wire it into the app

**Files:** src/taskboard35_api/tasks/__init__.py, src/taskboard35_api/tasks/schemas.py, src/taskboard35_api/tasks/store.py, src/taskboard35_api/tasks/api.py, src/taskboard35_api/main.py, tests/conftest.py, tests/test_task_store.py
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7
**Goal:** clients can create tasks with a title and optional due date and list them, held in process memory, with the validation, ordering and limit of the spec and the exact contract in design.md.

**Implementation notes:**
- `schemas.py`: `TaskCreate` with `title: StrictStr` (`min_length=1`, `max_length=200`, field validator rejecting `title.strip() == ""`, value kept unchanged) and `due_date: StrictStr | None = None` (validator: `re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)` then `date.fromisoformat(v)`; raise `ValueError` on either failure so pydantic reports `loc` `["body", "due_date"]`). `Task` response model `id: int, title: str, due_date: str | None`.
- `store.py`: `TaskStore(limit=1000)` with `add`, `list`, `clear` under one `threading.Lock`; `add` raises `TaskLimitReachedError(limit)` when `len == limit`, otherwise assigns `next_id` (starting at 1) and appends. Module instance `task_store` and `get_task_store()` dependency.
- `api.py`: `router = APIRouter(tags=["tasks"])`; `POST /tasks` (`status_code=201`, `response_model=Task`, store via `Depends(get_task_store)`), catching `TaskLimitReachedError` into `HTTPException(409, f"Task limit of {limit} reached")`; `GET /tasks` (`response_model=list[Task]`). Sync `def` handlers.
- Log a structured `task_created` event (id only, not the title) via structlog.
- `__init__.py` re-exports `router`; `main.py` calls `app.include_router(router)`; no other change to main.
- `tests/conftest.py`: add an autouse fixture that calls `task_store.clear()` before each test; keep the existing `client` fixture.
- `tests/test_task_store.py`: unit tests of `TaskStore` (ids increase, order, `clear` resets ids, limit raises without storing).
- mypy strict must pass (`devbox run quality`).

**Done when:** the acceptance tests for AC-001.1 to AC-001.7 pass, `tests/test_task_store.py` passes, and `devbox run ci` is green.
