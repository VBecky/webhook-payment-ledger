# Backend Concepts Matrix

Status: **Implemented+test** (executed test asserts it) · **Implemented**
(code/config, not executed here) · **Designed** (documented) · **N/A**.

| Concept | Status | Where / evidence |
|---|---|---|
| REST design + versioning (`/api/v1/`) | Implemented+test | `config/urls.py`; whole suite |
| JWT auth + refresh rotation | Implemented+test | `apps/users`; `test_register_login_refresh_me` |
| RBAC / object-level isolation (owner vs staff) | Implemented+test | owner-scoped querysets; isolation tests (404 for foreign) |
| Validation + serializers | Implemented+test | DRF serializers, password validators, money-string lines |
| Pagination / filtering / search / ordering | Implemented+test | `StandardPagination` (cap 100), Search/Ordering filters |
| OpenAPI / Swagger | Implemented+test | drf-spectacular; schema validate gate + docs test |
| Structured errors | Implemented+test | `apps/core/errors.py` envelope |
| Request-ID + logging | Implemented+test | middleware; header test; audit log |
| Throttling / rate limiting | Implemented | webhook 120/min, auth 20/min scopes (not load-tested) |
| CORS + security headers | Implemented | corsheaders env allowlist (not exercised); security-header test passes; prod HSTS/secure cookies config only |
| Caching (Redis + local fallback) + invalidation | Implemented+test | versioned balances cache, bumped on posting; Redis via `REDIS_URL` (locmem tested) |
| DB modelling / indexes / unique+check constraints | Implemented+test | constraints proven by bypassing service in tests |
| Transactions (`atomic`) | Implemented+test | posting/webhook/outbox single-transaction tests |
| `select_for_update` + deadlock-safe ordering | Implemented | ascending-id locking; SQLite cannot prove PG blocking |
| N+1 optimisation (select/prefetch_related) | Implemented+test | query-count test ≤6 for 10 entries with lines |
| Migrations | Implemented+test | generated, `--check --dry-run` gate, clean-room migrate |
| Celery async + retries/backoff + DLQ + beat | Implemented+test | eager execution; backoff/DLQ/sweeper tests; real broker not run |
| Outbox pattern | Implemented+test | same-transaction row, `on_commit` dispatch, sweeper |
| Idempotency | Implemented+test | event-id + idempotency-key dedup, 409 on payload conflict, FAILED-event provider retry reprocesses exactly once (audit round) |
| Webhooks (HMAC, replay window, dedup) | Implemented+test | `apps/webhooks/security.py`; tamper/stale/duplicate tests; refund cap per original payment reference (audit round) |
| State machines | Implemented+test | webhook RECEIVED→…→PROCESSED/FAILED/IGNORED; outbox PENDING→PUBLISHED/FAILED/DEAD_LETTER |
| Audit logging | Implemented+test | append-only `AuditLog`, owner-scoped API |
| File storage / presigned URLs | N/A | no file domain in a ledger; would use S3 presigned PUT + confirm endpoint |
| Full-text search | N/A | reference/description search suffices; PG `SearchVector` noted as future |
| Health / readiness | Implemented+test | live + DB-checking ready |
| Env config + secrets | Implemented | settings split; prod refuses missing secrets (code, not boot-tested) |
| Docker / compose | Implemented | Dockerfile + compose web/worker/beat/pg/redis; not built (no Docker here) |
| CI | Implemented | GitHub Actions workflow; not run on GitHub |
| Admin | Implemented+test | read-only ledger/webhook/audit admin; registration test |
| Seed/demo management command | Implemented+test | `seed_demo`, idempotency test |
| Observability notes | Designed | request-id/audit now; metrics/tracing in ops doc |
| Backup / ops runbook | Designed | `docs/07-deployment-ops.md`; restore drill not performed |
