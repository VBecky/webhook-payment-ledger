# 05 — Testing & QA Specification

## Strategy
Pytest + pytest-django, SQLite in-memory, Celery eager, no network.
Three recorded cycles (see project report):
1. Full suite + ruff + `manage.py check` + migration check + OpenAPI validate.
2. Hardening tests added from P0 requirements (negative/security/edge/
   race-branch/query-count), fix, rerun full suite + coverage.
3. Clean-room: extract shipped zip, fresh venv, migrate empty DB, full
   suite + endpoint smoke; fix packaging gaps and re-zip.

## What is asserted, not assumed
Signature valid/invalid/stale/tampered; duplicates by event id and by
idempotency key; payload-conflict 409; DB unique/check constraints by
bypassing the service; unbalanced/zero/negative/float money; immutability;
reversal restoring balances; refund bounds; owner isolation (404, not 403,
for foreign objects); outbox on-commit dispatch, backoff, DLQ, manual
retry, sweeper; cache invalidation; bounded query counts; pagination cap;
structured errors; request-id; seed idempotency; admin registration.

## Honest limits
SQLite does not prove PostgreSQL `SELECT ... FOR UPDATE` blocking or Redis
broker behaviour; those paths are implemented and labelled IMPLEMENTED in
the RTM, with compose/CI providing the real services.
