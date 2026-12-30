# 01 — Software Requirements Specification

## Functional
1. Register/login/refresh with JWT; `GET /auth/me/`.
2. Merchants own ledger accounts (5 types, currency, cached balance,
   `allow_negative` flag); staff see all, others only their own.
3. Manual balanced journal entries via API; reversal entries correct mistakes.
4. Webhook ingestion `POST /webhooks/payments/` for `payment.succeeded`,
   `payment.failed`, `refund.succeeded` from a simulated provider.
5. Exactly-once money movement under duplicate/concurrent delivery.
6. Refunds bounded by available revenue balance.
7. Receipt notification via transactional outbox + Celery, retries with
   exponential backoff, dead-letter after max attempts, manual retry.
8. Read APIs: accounts (+cached balances summary), journal entries, ledger
   lines, webhook events, outbox/dead-letter, audit logs — paginated,
   filterable, searchable, orderable where meaningful.
9. Failed webhook reprocessing by owner/staff.
10. Health liveness/readiness; OpenAPI schema + Swagger UI.

## Non-functional
- Money `Decimal(19,2)`; floats rejected at the service boundary.
- Structured errors `{error:{code,message,details,request_id}}`.
- Request-id on every response; webhook/auth throttling.
- Secrets from environment; prod settings refuse to boot without them.
- Query-count-bounded list endpoints (prefetch/select_related, tested).

## Acceptance
Requirement-level acceptance criteria and evidence live in
`requirements-traceability-matrix.md`. VERIFIED means an executed passing
test asserts the criteria.
