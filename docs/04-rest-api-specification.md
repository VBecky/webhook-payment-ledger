# 04 — REST API Specification (base `/api/v1/`)

Auth: `Authorization: Bearer <JWT>` except webhook + health + register/login.
Errors: `{error:{code,message,details,request_id}}`. Lists paginate
(`page`, `page_size` ≤ 100) as `{count,next,previous,results}`.

| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/auth/register/` | public | username/email/password (validated) |
| POST | `/auth/login/` | public | returns access+refresh |
| POST | `/auth/refresh/` | public | rotated refresh |
| GET | `/auth/me/` | user | |
| GET/POST/PATCH | `/accounts/` | owner/staff | search, `type/currency/is_active` filters, ordering; balance read-only |
| GET | `/accounts/balances/` | owner/staff | versioned cache, `cached` flag |
| GET/POST | `/journal-entries/` | owner/staff | POST = manual balanced entry; no PATCH/DELETE (405) |
| POST | `/journal-entries/{id}/reverse/` | owner/staff | mirror entry |
| GET | `/ledger-lines/` | owner/staff | `account`, `direction` filters |
| POST | `/webhooks/payments/` | provider (HMAC) | see below |
| GET | `/webhook-events/` | owner/staff | `status`, `event_type` filters, search |
| POST | `/webhook-events/{id}/reprocess/` | owner/staff | FAILED retry; PROCESSED = duplicate no-op |
| GET | `/outbox-events/`, `/outbox-events/dead-letter/` | owner/staff | `status` filter |
| POST | `/outbox-events/{id}/retry/` | owner/staff | DLQ retry resets budget |
| GET | `/audit-logs/` | owner/staff | `action` filter, search |
| GET | `/health/live/`, `/health/ready/` | public | readiness checks DB |
| GET | `/api/schema/`, `/api/docs/` | public | OpenAPI + Swagger |

## Webhook contract
Headers: `X-Webhook-Signature: t=<unix>,v1=<hmac_sha256(secret, "t."+raw_body)>`,
optional `Idempotency-Key`. Body:
```json
{"id":"evt_123","type":"payment.succeeded","created":1735689600,
 "data":{"merchant_id":1,"amount":"100.00","currency":"ETB",
         "reference":"order-1","customer_email":"buyer@example.com"}}
```
Responses: 200 processed/ignored/duplicate (`duplicate:true`), 401 bad or
stale signature, 400 malformed, 409 idempotency payload conflict,
413 oversized, 422 business failure (stored FAILED, reprocessable).
