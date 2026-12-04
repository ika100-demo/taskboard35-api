# Architecture decision records

| ADR | Decision |
|---|---|
| [001](001-postgres-persistence.md) | Postgres via psycopg 3 sync with a per-request connection pool; the service creates its schema with idempotent DDL under an advisory lock; tests use a throwaway Postgres from devbox |
