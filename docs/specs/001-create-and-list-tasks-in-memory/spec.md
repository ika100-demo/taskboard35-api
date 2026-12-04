---
spec_id: 001-create-and-list-tasks-in-memory
title: Create and list tasks in memory
status: done
priority: P1
shape: service-python
---

# 001 — Create and list tasks in memory

## Problem

The Task API serves only health and documentation endpoints, so no client can record a task or see what is on the board. This first feature gives clients the core of the board: create a task with a title and an optional due date, and list all tasks. Tasks are kept in the service's memory only, because the system declares no database yet; this keeps the first slice small and shows the API end to end in dev.

## Stories

As a client of the Task API, I want to create a task with a title and, if I like, a due date, so that it is recorded on the board.

As a client of the Task API, I want to list all tasks, so that I can show what is on the board.

## Acceptance criteria

- **AC-001.1** Given a running service, when a client without any credentials sends `POST /tasks` with JSON `{"title": "Buy milk", "due_date": "2026-12-24"}`, then the response is `201` with JSON `{"id": <positive integer>, "title": "Buy milk", "due_date": "2026-12-24"}`. (smoke)
- **AC-001.2** Given a running service, when a client sends `POST /tasks` with JSON `{"title": "Call Anna"}` (no `due_date`, or `"due_date": null`), then the response is `201` and the returned task has `"due_date": null`. (smoke)
- **AC-001.3** Given tasks were created, when a client sends `GET /tasks`, then the response is `200` with a JSON array that contains every created task with the same `id`, `title` and `due_date` as returned on creation, ordered by creation (oldest first), and each new task has an `id` greater than every earlier one. (smoke)
- **AC-001.4** Given a running service, when a client sends `POST /tasks` whose `title` is missing, not a string, empty, only whitespace, or longer than 200 characters, then the response is `422` with an error body naming the field `title`, and no task is added to `GET /tasks`.
- **AC-001.5** Given a running service, when a client sends `POST /tasks` whose `due_date` is not a calendar date in the form `YYYY-MM-DD` (for example `"24.12.2026"`, `"2026-02-30"` or `"2026-12-24T10:00:00"`), then the response is `422` with an error body naming the field `due_date`, and no task is added to `GET /tasks`.
- ~~**AC-001.6**~~ superseded by AC-002.1 on 2026-12-04: Given a freshly started service, when a client sends `GET /tasks`, then the response is `200` with `[]`; tasks created before a restart are gone after it.
- **AC-001.7** Given 1000 tasks already exist, when a client sends another valid `POST /tasks`, then the response is `409` with an error body saying the task limit of 1000 is reached, and `GET /tasks` still returns 1000 tasks.

## Non-goals

- Persistent storage (a database); tasks are lost on restart or redeploy, and each running instance has its own tasks.
- Updating, completing or deleting tasks.
- Filtering, sorting options or pagination of the list.
- Further task fields (description, status, assignee, priority).
- User accounts or per-user task lists.
- Authentication and access control: any client that can reach the service may create and list tasks, in every environment; access control follows in a later spec.

## Assumptions

- **A1** Endpoints are `POST /tasks` and `GET /tasks`, fields `id`, `title`, `due_date` in snake_case (other option: `/api/v1/tasks`, camelCase `dueDate`; affects AC-001.1 to AC-001.7).
- **A2** `id` is a positive integer assigned by the service, increasing in creation order (other option: UUID string; affects AC-001.1, AC-001.3).
- **A3** `due_date` is a date only, ISO `YYYY-MM-DD`, with no time or time zone; dates in the past are accepted (other option: full timestamp, or reject past dates; affects AC-001.1, AC-001.5).
- **A4** `title` is 1 to 200 characters, must contain a non-whitespace character, and is stored and returned exactly as sent (other option: trim surrounding whitespace, other length limit; affects AC-001.4).
- **A5** Invalid input answers `422` in the service's standard validation error format naming the field (other option: `400` with a custom body; affects AC-001.4, AC-001.5).
- **A6** The list returns all tasks, oldest first, without pagination (other option: newest first, paginated; affects AC-001.3).
- **A7** At most 1000 tasks are kept, further creates answer `409`, so memory stays bounded (other option: no limit, or drop the oldest; affects AC-001.7).
- **A8** Unknown fields in the request body are ignored (other option: reject with `422`; affects AC-001.1).

## Open questions

- ~~Anyone who can reach the service may create and list tasks, with no authentication, in every environment it is deployed to; is that acceptable for this spec? (suggested: yes, no authentication for now, access control in a later spec; affects AC-001.1, AC-001.2, AC-001.3)~~ Answered 2026-12-04: yes, no authentication for now; access control in a later spec. Folded into AC-001.1 to AC-001.3 (no credentials needed) and Non-goals.

## Changelog

- 2026-12-04 created
- 2026-12-04 priority P1 proposed: P1: normal bug or feature
- 2026-12-04 amended: access question answered (no authentication for now); authentication added as non-goal, AC-001.1 clarified (no credentials needed)
- 2026-12-04 approved
- 2026-12-04 building
- 2026-12-04 done
- 2026-12-04 AC-001.6 superseded by AC-002.1
