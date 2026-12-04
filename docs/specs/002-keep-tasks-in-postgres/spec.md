---
spec_id: 002-keep-tasks-in-postgres
title: Keep tasks in Postgres
status: done
priority: P1
shape: service-python
parent: ika100-demo/taskboard35-gitops:001-persistent-tasks-in-postgres-viewed-and
---

# 002 — Keep tasks in Postgres

## Problem

The Task API keeps tasks in its memory, so every restart or redeploy empties the board and each running instance has its own tasks; nobody can rely on what they recorded. Tasks can only be seen and created by calling the API directly, and the freshly created website shows nothing of the board. This feature keeps tasks in a Postgres database that belongs to the system, so they survive restarts and are the same for every instance, and lets people see and create tasks in the web UI.

## System context

Slice of the system plan `001-persistent-tasks-in-postgres-viewed-and` in `ika100-demo/taskboard35-gitops` for `taskboard35-api` (service-python). The system criteria and the contract below are binding: every criterion of this spec implements one of them and names it: `(system AC-<NNN>.<n>)`.

### System criteria

- **AC-001.1** Given tasks were created with `POST /tasks`, when the Task API is restarted or redeployed, then `GET /tasks` returns the same tasks with the same `id`, `title` and `due_date`, oldest first, and the next created task gets an `id` greater than every earlier one.
- **AC-001.2** Given the Task API runs with 2 instances, when a task is created through one request, then every following `GET /tasks`, whichever instance answers it, contains that task.
- **AC-001.3** Given the database is unreachable, when a client sends `GET /tasks` or `POST /tasks`, then the response is `503` with an error body saying the task store is unavailable, no task is created, and the service's readiness check reports not ready; when the database is reachable again, both requests succeed again without a restart of the service.

### Contract

The Task API (`taskboard35-api`) is the provider; the web UI (`taskboard35-web`) calls it from its server over
`API_URL` (in the cluster `http://taskboard35-api`). No authentication on any endpoint (non-goal). JSON bodies,
`Content-Type: application/json`.

### `GET /tasks`

- `200` JSON array of `{"id": int, "title": str, "due_date": str | null}`: every task, ordered by `id` ascending
  (oldest first), no pagination. `due_date` is `YYYY-MM-DD` or `null`.
- `503` `{"detail": "Task store unavailable"}` when the database cannot be reached.

### `POST /tasks`

Request: `{"title": str, "due_date": str | null}`; `due_date` may be absent; other fields are ignored.

- `201` the created task `{"id": int, "title": str, "due_date": str | null}`; `title` and `due_date` exactly as sent.
- `422` validation error, FastAPI format (see Errors); `loc` is `["body", "title"]` or `["body", "due_date"]`.
- `409` `{"detail": "Task limit of 1000 reached"}` when 1000 tasks exist; nothing is stored.
- `503` `{"detail": "Task store unavailable"}` when the database cannot be reached; nothing is stored.

### `GET /ready`, `GET /health` (platform probes, not called by the web UI)

- `/ready`: `200` `{"status": "ready"}` when a database check succeeds, `503` `{"status": "not ready"}` otherwise.
- `/health`: `200` `{"status": "ok"}` while the process runs, independent of the database.

### Rules

```yaml
rules:
  - id: missing
    endpoint: POST /tasks
    field: title
    kind: required
    value: true
    provider: taskboard35-api
    consumers: [taskboard35-web]
  - id: string_too_short
    endpoint: POST /tasks
    field: title
    kind: min_length
    value: 1
    provider: taskboard35-api
    consumers: [taskboard35-web]
  - id: string_too_long
    endpoint: POST /tasks
    field: title
    kind: max_length
    value: 200
    provider: taskboard35-api
    consumers: [taskboard35-web]
```

The rule ids are the FastAPI/pydantic error `type` values the API already answers for these violations, so the
provider's existing `422` body satisfies the contract without a change.

Prose rules no tool checks (both sides implement them):

- `title` must contain at least one non-whitespace character; the API answers `422` with `loc` `["body", "title"]`
  (`type` `value_error`). The web UI checks it before sending.
- `due_date` is absent, `null`, or a string `YYYY-MM-DD` that is a real calendar date (past dates allowed); anything
  else answers `422` with `loc` `["body", "due_date"]`. The web UI sends an empty date field as `null` and checks the
  date before sending.
- `title` is sent exactly as entered, without trimming.

### Errors

```yaml
errors:
  status: 422
  body:
    list: detail
    field: loc
    rule: type
    message: msg
  unlisted:
    message: "The task could not be created. Please try again later."
```

`loc` is a path such as `["body", "title"]`; the field is its last element (a consumer also accepts a plain string
`"title"`). The web UI shows each item's `msg` next to that field.

Other statuses on `POST /tasks`: `409` shows "The task limit of 1000 is reached." at the form; `503` shows "The task
store is unavailable. Please try again later." at the form. Any status the contract does not list, a body that is
not the documented JSON, a refused connection, or a timeout shows the `unlisted` message at the form; the entered
values stay in the form in every case.

On `GET /tasks`, any answer other than `200` with a JSON array (including `503`, a refused connection, the gateway's
`503` when no API instance is ready, or a timeout) shows "Tasks could not be loaded. Please try again later." in
place of the list. No error trace or stack is ever rendered; the web server logs the cause.

### Timeouts

- Web server to API, `GET /tasks`: 5 seconds, no retry; then the load message above.
- Web server to API, `POST /tasks`: 5 seconds, no automatic retry (a retry could create the task twice); then the
  `unlisted` message, values kept.
- API to Postgres: connect timeout 2 seconds and statement timeout 2 seconds, so a request with the database down
  answers `503` within 5 seconds, before the web UI gives up.
- `GET /ready`: its database check is bounded so it answers within 1 second (the probe's timeout).
- When the database comes back, the pool reconnects on the next request; requests and `/ready` succeed again within
  10 seconds without a restart.
- When the API is down or not ready, the web UI stays ready itself and keeps serving the page with the messages
  above.

### Contract rules

Copy: `contract/001-persistent-tasks-in-postgres-viewed-and.json`, from plan `001-persistent-tasks-in-postgres-viewed-and` at `ika100-demo/taskboard35-gitops@009d8ea`. The repo's contract check reads it.

| Rule | Endpoint | Field | Kind | Value | Status | Role |
|---|---|---|---|---|---|---|
| missing | POST /tasks | title | required | True | 422 | provider |
| string_too_long | POST /tasks | title | max_length | 200 | 422 | provider |
| string_too_short | POST /tasks | title | min_length | 1 | 422 | provider |

Errors: status 422; body `detail[]` of objects with `loc`, `type`, `msg`; responses the contract does not list: show "The task could not be created. Please try again later.".

### Provided by the system

The gitops part of this plan wires these for this repo; rely on them, do not ask for them again:

- resource `postgres`: env `DATABASE_URL`, `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`
- replicas `2` in `dev`

### Notes for this repo

Supersedes the in-memory store of spec 001-create-and-list-tasks-in-memory: its AC-001.6 is replaced (see the
criterion marked `replaces`), and its non-goal "Persistent storage (a database)" no longer holds; remove it in
that spec. All other criteria of that spec (422 rules, 409 limit, response shapes) stay active and unchanged.
Connection settings come from the environment the platform sets for `uses: [postgres]` (`DATABASE_URL`, plus the
PG* variables); read nothing else. No data migration from memory (system A2).

## Stories

<!-- As a <persona>, I want <goal>, so that <benefit>. -->

## Acceptance criteria

- **AC-002.1** Given tasks were created with `POST /tasks`, when the service process is stopped and started again against the same database (`DATABASE_URL`), then `GET /tasks` returns `200` with the same tasks with the same `id`, `title` and `due_date`, oldest first, and the next `POST /tasks` returns an `id` greater than every earlier one (system AC-001.1) (replaces AC-001.6)
- **AC-002.2** Given an empty database, when two instances of the service start at the same time against it, then both report ready on `GET /ready` and `GET /tasks` on each returns `200` with `[]` (system AC-001.1)
- **AC-002.3** Given two instances of the service connected to the same database, when a task is created with `POST /tasks` on one, then every following `GET /tasks` on either instance contains it with the same `id`, `title` and `due_date` (system AC-001.2)
- **AC-002.4** Given two instances connected to the same database and 999 stored tasks, when several valid `POST /tasks` are sent to both instances at once, then exactly one answers `201`, the others answer `409` with `{"detail": "Task limit of 1000 reached"}`, and `GET /tasks` returns 1000 tasks (system AC-001.2)
- **AC-002.5** Given the database is unreachable, when a client sends `GET /tasks` or `POST /tasks`, then the response arrives within 5 seconds with status `503` and body `{"detail": "Task store unavailable"}`, no task is stored, `GET /ready` answers `503` within 1 second, and `GET /health` still answers `200` (system AC-001.3)
- **AC-002.6** Given the database was unreachable and is reachable again, when a client sends `GET /tasks` and a valid `POST /tasks`, then within 10 seconds they answer `200` and `201` and `GET /ready` answers `200`, without a restart of the service process (system AC-001.3)
- **AC-002.7** Given the deployed dev instance with 2 replicas, when the smoke test creates a task titled `smoke-<uuid>` and then sends `GET /tasks` 10 times, then every response contains that task (system AC-001.2)

## Non-goals

## Assumptions

<!-- Spec 149: decisions taken by default, approved with the spec. One bullet each: - **A1** <the decision> (other option: <…>; affects AC-…). A revised one is struck through (~~…~~), never deleted. -->

## Open questions

<!-- Only what may not be decided by default (spec 149): security or access, money, destroying or migrating data, or a request too ambiguous to build. Approval is refused while any is open. Strike answered ones (~~…~~) and fold the answer into the criteria. -->

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-04 created from the system plan, with its criteria (spec 147)
- 2026-12-04 approved
- 2026-12-04 building
- 2026-12-04 done
