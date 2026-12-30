# Idempotent Webhook & Payment Ledger

A Django/DRF backend that ingests payment-provider webhooks **exactly once**
and posts them to an **immutable double-entry ledger**, with a transactional
outbox driving Celery receipt notifications (retries, backoff, dead-letter).

Built by **Bekuma Biranu** as a portfolio project. The payment provider is
simulated; there are no real payment credentials or live transactions.

## What this proves

- **HMAC-SHA256 webhook verification** over the raw body with a timestamp
  replay window and constant-time comparison — tampered or stale requests
  are rejected before anything is stored.
- **Idempotency enforced by the database**: unique constraints on
  `(provider, provider_event_id)` and `(provider, idempotency_key)` mean
  duplicate/concurrent deliveries cannot double-post; key reuse with a
  different payload returns `409`.
- **Double-entry accounting**: balanced journal entries only, `Decimal`
  money (floats rejected), cached balances updated in the same transaction
  as the lines, posted entries immutable — corrections are reversal entries.
- **Concurrency safety**: `transaction.atomic()` + `select_for_update()` on
  accounts in deterministic (ascending-id) order to avoid deadlocks.
- **Transactional outbox**: the receipt task row is written in the payment
  transaction and dispatched via `transaction.on_commit`, with a Celery
  beat sweeper, exponential backoff and a dead-letter queue with manual retry.
- **Refund integrity**: refunds are tied to the original payment
  reference + currency; cumulative refunds can never exceed cumulative
  payments for that reference, so other orders' money cannot fund a
  second refund. Provider retries of a FAILED event reprocess exactly once.
- Owner-scoped APIs (foreign objects return 404), JWT auth, structured
  errors with request-ids, throttling, versioned balance caching, audit log,
  OpenAPI docs, and a requirement traceability matrix where VERIFIED means
  an executed test asserts it.

```mermaid
flowchart LR
    P[Provider] -->|signed webhook| W[Verify + dedup]
    W --> S[Process: atomic posting]
    S --> L[(Ledger: accounts/entries/lines)]
    S --> O[(Outbox)]
    O -->|on_commit| C[Celery: receipt/retry/DLQ]
    M[Merchant] -->|JWT| API[Read APIs] --> L
```

## Quickstart (local, SQLite + eager Celery)

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo        # demo merchant, id=1, 250.00 ETB sample
.venv/bin/python manage.py runserver
```

Swagger UI: <http://localhost:8000/api/docs/>

## Signing a webhook

Header: `X-Webhook-Signature: t=<unix>,v1=<hmac_sha256(secret, "t." + raw_body)>`
(dev secret default: `whsec_dev_only_change_me`; set `WEBHOOK_SIGNING_SECRET`).

```python
import hashlib, hmac, json, time, urllib.request

payload = {"id": "evt_123", "type": "payment.succeeded", "created": int(time.time()),
           "data": {"merchant_id": 1, "amount": "100.00", "currency": "ETB",
                    "reference": "order-1", "customer_email": "buyer@example.com"}}
raw = json.dumps(payload).encode()
ts = int(time.time())
sig = hmac.new(b"whsec_dev_only_change_me", f"{ts}.".encode() + raw, hashlib.sha256).hexdigest()
req = urllib.request.Request(
    "http://localhost:8000/api/v1/webhooks/payments/", data=raw,
    headers={"Content-Type": "application/json",
             "X-Webhook-Signature": f"t={ts},v1={sig}",
             "Idempotency-Key": "order-1-payment"})
print(urllib.request.urlopen(req).read().decode())
# Send it again: {"status": "PROCESSED", "duplicate": true, ...} — no double credit.
```

## API summary

`POST /api/v1/auth/register|login|refresh/`, `GET /auth/me/`,
`GET/POST/PATCH /accounts/` (+`/accounts/balances/`),
`GET/POST /journal-entries/` (+`/{id}/reverse/`), `GET /ledger-lines/`,
`POST /webhooks/payments/`, `GET /webhook-events/` (+`/{id}/reprocess/`),
`GET /outbox-events/` (+`/dead-letter/`, `/{id}/retry/`),
`GET /audit-logs/`, `GET /health/live|ready/`, `/api/schema/`, `/api/docs/`.
Full spec: `docs/04-rest-api-specification.md`.

## Environment variables

See `.env.example`: `DJANGO_SECRET_KEY`, `WEBHOOK_SIGNING_SECRET`,
`POSTGRES_*`, `CELERY_BROKER_URL`, `REDIS_URL`, `CORS_ALLOWED_ORIGINS`, …
Production settings (`config.settings.prod`) refuse to boot without secrets
and use PostgreSQL + Redis.

## Docker

`docker compose up --build` — postgres, redis, web (migrate + gunicorn),
worker, beat. (Compose file provided; it was not built on the machine where
this project was developed, which has no Docker.)

## Tests

```bash
.venv/bin/python -m pytest --cov=apps --cov=config
.venv/bin/ruff check .
```

134 tests, 94% coverage after the independent audit round (43 adversarial tests added; see report) (SQLite in-memory, Celery eager — see
`docs/requirements-traceability-matrix.md` for what is VERIFIED vs
IMPLEMENTED vs DESIGNED, and `docs/backend-concepts-matrix.md`).

## Honest limitations

- Simulated provider and simulated receipt delivery (no SMTP/payment network).
- Not deployed; Docker/Redis/PostgreSQL paths are configured but were not
  run in the development environment — row-locking behaviour is therefore
  implemented, not proven, here. CI workflow is provided, not yet run.
- Single currency per entry; no FX conversion. One provider secret.
