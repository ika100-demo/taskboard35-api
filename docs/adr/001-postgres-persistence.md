# ADR-001: Postgres persistence

**Status:** Proposed (2026-12-04)

## Context

Spec 002 moves tasks from memory to the system's Postgres. The service runs with several replicas, must reconnect after a database outage without a restart, and must be testable without an external database. Details: docs/specs/002-keep-tasks-in-postgres/design.md.

## Decision

Postgres via psycopg 3 sync with a per-request connection pool; the service creates its schema with idempotent DDL under an advisory lock; tests use a throwaway Postgres from devbox

## Consequences

Easier: tasks survive restarts and are shared by all instances; outages recover without a restart. Harder: tests need a throwaway Postgres (postgresql@16 in devbox); the database user needs CREATE rights on the default schema. A later change must keep the schema creation idempotent and concurrency-safe.
