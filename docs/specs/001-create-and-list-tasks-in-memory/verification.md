# Verification — 001 Create and list tasks in memory

**Result:** pass
**Commit:** 5285ee7 · **Base:** 82f1fae · **Trace:** 7/7 criteria named by tests (smoke: AC-001.1, AC-001.2, AC-001.3)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-001.1 | met | `tests/test_tasks.py::test_create_task_with_due_date`, `::test_unknown_fields_are_ignored`; smoke `tests/test_smoke_tasks.py::test_smoke_create_task_with_due_date` | `src/taskboard35_api/tasks/api.py:20`, `src/taskboard35_api/tasks/store.py:27`, `src/taskboard35_api/main.py:25` | Asserts 201, exact key set, positive non-bool int id, title and due_date; client sends no credentials and no auth middleware exists (`main.py:23-27`). |
| AC-001.2 | met | `tests/test_tasks.py::test_create_task_without_due_date` (absent and `null`); smoke `::test_smoke_create_task_without_due_date` | `src/taskboard35_api/tasks/schemas.py:17`, `schemas.py:29-30` | Asserts 201 and `due_date is None` for both variants. |
| AC-001.3 | met | `tests/test_tasks.py::test_list_returns_created_tasks_in_order`; smoke `::test_smoke_created_tasks_are_listed_in_order`, `::test_smoke_list_tasks_read_only` | `src/taskboard35_api/tasks/api.py:31-34`, `store.py:31-35`, `store.py:37-40` | `GET /tasks` equals the list of creation responses (same id, title, due_date, order); ids sorted and unique, so strictly increasing. |
| AC-001.4 | met | `tests/test_tasks.py::test_invalid_title_rejected` (missing, null, number, list, empty, whitespace, 201 chars), `::test_title_of_200_characters_accepted` | `src/taskboard35_api/tasks/schemas.py:16`, `schemas.py:19-24` | Asserts 422, an error whose `loc` ends in `title`, and `GET /tasks == []`. Boundary 200 accepted. |
| AC-001.5 | met | `tests/test_tasks.py::test_invalid_due_date_rejected` (`24.12.2026`, `2026-02-30`, `2026-12-24T10:00:00`, int, bool, non-object body) | `src/taskboard35_api/tasks/schemas.py:10`, `schemas.py:26-37` | Asserts 422, `loc` ending in `due_date` (or `["body"]` for non-object), and no task stored. Strict string plus regex plus `date.fromisoformat` reject every listed form. |
| AC-001.6 | met | `tests/test_tasks.py::test_fresh_service_lists_no_tasks` | `src/taskboard35_api/tasks/store.py:22-25`, `store.py:51` | Asserts `[]` when fresh; creates one task; reloads the store module (restart simulation) and asserts `[]`. The old `get_task_store` reads the module global, so it sees the new empty store; `api.py:25` uses `store_module.TaskLimitReachedError` so the reload stays consistent. |
| AC-001.7 | met | `tests/test_tasks.py::test_task_limit_of_1000` | `src/taskboard35_api/tasks/store.py:30-31`, `store.py:13-14`, `api.py:24-25` | Posts 1000 real tasks, asserts 409 with `{"detail": "Task limit of 1000 reached"}` and 1000 listed. Check and insert under one lock. |

## Non-goals

No persistence, no update/complete/delete routes, no filtering/sorting/pagination, no extra task fields, no user accounts, no authentication added. No template-owned layout changed: `main.py` gains only the router import and `include_router` (`main.py:16`, `main.py:25`). ✔

## Deviations from the plan

- `tests/test_tasks.py` and `tests/test_smoke_tasks.py` are in no task's `files`: they are the acceptance and smoke tests written before the build (red commit 3b54300, unchanged per test-diff). Acceptable.
- `api.py:15` builds `APIRouter()` without `tags=["tasks"]` from the plan notes: affects only the OpenAPI grouping, no criterion. Acceptable.
- `store.py:30` checks `len >= limit` where the plan says `== limit`: equivalent under the lock, safer. Acceptable.
- Task t1 is `done: true`. No `ux.md` (API only).

## Contract

Matches `design.md`: endpoints, field names, 201/422/409 bodies, `loc` values, 409 message naming the configured limit, unknown fields ignored (pydantic default), ids from 1 increasing by 1, `TaskStore` signatures and `get_task_store` seam. ✔

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/test_smoke_tasks.py` | AC-001.3 | Smoke tests create 4 tasks per run and nothing deletes them, so repeated dev runs without a restart eventually hit the 1000-task limit (inherent to the spec: no delete endpoint, non-goal). |

## Mutation check (report only)

16 of 20 mutants of the changed code were caught by the acceptance tests (80 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard35_api/tasks/schemas.py:30 return value → None`
- `src/taskboard35_api/tasks/store.py:24 1 → 2`
- `src/taskboard35_api/tasks/store.py:33 1 → 2`
- `src/taskboard35_api/tasks/store.py:46 1 → 2`
