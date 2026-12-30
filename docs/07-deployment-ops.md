# 07 — Deployment & Operations

## Local
SQLite + eager Celery: `migrate`, `seed_demo`, `runserver`. See README.

## Compose (provided, not run on the build machine — no Docker there)
`docker compose up --build` starts postgres, redis, web (migrate +
gunicorn), worker, beat, with healthchecks and env-driven secrets.

## CI
GitHub Actions: ruff, check, migration check, OpenAPI validate, pytest with
coverage; Postgres/Redis services declared for future DB-specific tests.
Not yet run on GitHub — labelled IMPLEMENTED, not VERIFIED.

## Ops runbook
- **Dead letters**: `GET /outbox-events/dead-letter/`; fix cause, then
  `POST /outbox-events/{id}/retry/` (resets attempt budget).
- **Failed webhooks**: `GET /webhook-events/?status=FAILED`, read
  `error_message`, fix, `POST .../reprocess/`.
- **Balance drift check**: compare `cached_balance` with sum of lines
  (`derived_balance`); any drift is a bug — entries are the source of truth.
- **Secret rotation**: rotate `WEBHOOK_SIGNING_SECRET` with the provider;
  old-secret signatures fail closed (401, tested).
- **Backups**: managed Postgres PITR/snapshots in real deployment; restore
  drill is DESIGNED, not performed here.
- **Observability**: request-id correlation, structured errors, audit log;
  metrics/tracing (Prometheus/Sentry) DESIGNED, not wired.
