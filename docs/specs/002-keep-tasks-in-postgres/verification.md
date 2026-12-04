# Verification — 002 Keep tasks in Postgres

**Result:** pass
**Commit:** 22ba2cc · **Base:** 3532df3 · **Trace:** 7/7 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-002.1 | met | `tests/test_postgres_tasks.py::test_restart_keeps_tasks_and_ids_grow` | `src/taskboard35_api/tasks/store.py:44`, `src/taskboard35_api/tasks/store.py:59`, `src/taskboard35_api/tasks/schema.py:12` | A new `create_app()` after the first one shut down counts as the restart (design "Testing seam"). The test asserts 200, the same list with the same `id`/`title`/`due_date`, ascending order, and that the next id is greater than the earlier ones. |
| AC-002.2 | met | `tests/test_postgres_tasks.py::test_two_instances_start_together_on_empty_database` | `src/taskboard35_api/tasks/schema.py:22`, `src/taskboard35_api/db.py:63`, `src/taskboard35_api/main.py:56` | Two apps start in parallel threads against `empty_database_url`. The test asserts `/ready` 200 `{"status":"ready"}` and `GET /tasks` 200 `[]` on each. The advisory lock serializes `CREATE TABLE`. |
| AC-002.3 | met | `tests/test_postgres_tasks.py::test_task_created_on_one_instance_is_listed_by_both` | `src/taskboard35_api/tasks/store.py:35`, `src/taskboard35_api/tasks/store.py:55` | A task created on instance a is in every later list from a and b, with the same fields. |
| AC-002.4 | met | `tests/test_postgres_tasks.py::test_concurrent_creates_at_999_allow_one` | `src/taskboard35_api/tasks/store.py:40-43`, `src/taskboard35_api/tasks/api.py:25` | The test pre-fills 999 rows and sends 8 concurrent POSTs spread over 2 instances. It asserts exactly one 201, the other answers 409 with the exact body, and 1000 tasks on both instances. |
| AC-002.5 | met | `tests/test_postgres_tasks.py::test_database_down_answers_503_quickly` | `src/taskboard35_api/db.py:68-70`, `src/taskboard35_api/db.py:76-86`, `src/taskboard35_api/tasks/api.py:27`, `src/taskboard35_api/tasks/api.py:38`, `src/taskboard35_api/main.py:51` | The test asserts GET and POST 503 with the exact body in under 5 s, `/ready` 503 in under 1 s, `/health` 200, and that no row was stored. The outage is simulated with the server stopped (connection refused). The blackhole/timeout path is bounded by `connect_timeout=2` + pool wait 1 s (`db.py:46-51`) but no acceptance test exercises it. |
| AC-002.6 | met | `tests/test_postgres_tasks.py::test_service_recovers_when_database_returns` | `src/taskboard35_api/db.py:40-56` (null pool, a new connection per request), `src/taskboard35_api/db.py:63-65` (schema retried until it succeeds) | Same app instance before, during and after the outage. The test asserts 200/201/200 within 10 s and `/ready` body `{"status":"ready"}`. |
| AC-002.7 | met | `tests/test_smoke_postgres_tasks.py::test_smoke_created_task_is_listed_on_every_replica` | shared store: `src/taskboard35_api/tasks/store.py:28` | The test creates `smoke-<uuid>`, then asserts 10 GETs with status 200, each containing the created task. It is marked `smoke` and `writes`. It runs only against deployed dev and is not yet executed (plan t3: checked after deploy). |

## Non-goals

The spec lists no non-goals. Nothing outside the feature was added: no authentication, no migration tool, no data migration from memory. No template-owned layout was changed. The only behaviour change beyond the criteria is the NUL check on `title` (`src/taskboard35_api/tasks/schemas.py:24`, 422 `value_error`). Without it Postgres would answer 500. design.md specifies it, and it does not touch the shared contract rules. ✔

## Deviations from the plan

- `tests/test_postgres_tasks.py`, `tests/test_smoke_postgres_tasks.py` and `tests/test_tasks.py` are in no task's `files`. They are the acceptance tests written by the testers; design.md "Testing seam" assigns the `test_tasks.py` change (AC-001.6 test and `_fresh_store` removed) to them. Acceptable.
- `docs/adr/001-postgres-persistence.md` and `docs/adr/README.md` are in no task's `files`. design.md announces the ADR. Acceptable.
- `contract/001-persistent-tasks-in-postgres-viewed-and.json`, `docs/backlog.md`, `docs/specs/001-.../spec.md` and the spec 002 docs were written by the platform commands (`--from-plan`, `cplat spec index`, the supersede note). Acceptable.
- Plan `human_steps` is open: spec 001 still lists the non-goal "Persistent storage (a database)" (spec 002 "Notes for this repo" asks for its removal). Only AC-001.6 was struck. Acceptable for this build, but it must be done via `/component:spec --amend 001`.
- All tasks t1 to t4 are `done: true`.

## Contract

The code matches design.md and the spec contract:
- 503 `{"detail": "Task store unavailable"}` on both routes (`api.py:27`, `api.py:38`).
- `/ready` returns `{"status": "ready"}` or 503 `{"status": "not ready"}` (`main.py:59-61`).
- `/health` does not touch the database.
- Timeouts are `connect_timeout=2`, `statement_timeout=2000`, pool wait 1.0 s and ready wait 0.8 s (`db.py:27-31`).
- The 422 rules are unchanged; the contract check passes (phase 3: test-fast green). ✔

## Smoke

- `tests/test_smoke_postgres_tasks.py::test_smoke_list_stable_across_replicas` (not a criterion test) can pass without the feature. A replica with its own in-memory store also returns a list sorted by id. It is a valid read-only check that the service is up, not evidence of shared storage.

## Mutation check (report only)

13 of 20 mutants of the changed code were caught by the acceptance tests (65 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard35_api/db.py:27 2 → 3`
- `src/taskboard35_api/db.py:31 10 → 11`
- `src/taskboard35_api/db.py:92 IsNot → Is`
- `src/taskboard35_api/db.py:82 return value → None`
- `src/taskboard35_api/db.py:85 False → True`
- `src/taskboard35_api/db.py:65 True → False`
- `src/taskboard35_api/main.py:66 return value → None`
