<div align="center">
Idempotent Webhook & Payment Ledger
Payment webhooks ingested exactly once, posted to an immutable double-entry ledger.
[!CI](https://github.com/VBecky/webhook-payment-ledger/actions/workflows/ci.yml)
[!Python 3.12](https://www.python.org/)
[!Django 5.2](https://www.djangoproject.com/)
[!DRF](https://www.django-rest-framework.org/)
[!PostgreSQL](https://www.postgresql.org/)
[!Celery](https://docs.celeryq.dev/)
[!Tests](#testing)
[!Coverage](#testing)
Quickstart · Architecture · API · Docs · Portfolio
</div>
A Django/DRF backend that ingests payment-provider webhooks exactly once and posts them to an immutable double-entry ledger, with a transactional outbox driving Celery receipt notifications (retries, backoff, dead-letter). Provider-agnostic: any provider that can sign webhooks with HMAC-SHA256 plugs in behind the same verification, deduplication and posting pipeline.
Tests
Coverage
CI
Requirements
134 passing
94%
GitHub Actions · PostgreSQL service
89 spec-first, traceability matrix
Highlights
Area
What is implemented
Webhook security
HMAC-SHA256 verification over the raw body, timestamp replay window, constant-time comparison — tampered or stale requests are rejected before anything is stored
Idempotency
Enforced by the database: unique constraints on (provider, provider_event_id) and (provider, idempotency_key); duplicate/concurrent deliveries cannot double-post; key reuse with a different payload returns 409
Double-entry accounting
Balanced journal entries only, Decimal money (floats rejected), cached balances updated in the same transaction as the lines, posted entries immutable — corrections are reversal entries
Concurrency safety
transaction.atomic() + select_for_update() on accounts in deterministic (ascending-id) order to avoid deadlocks
Transactional outbox
Receipt task row written in the payment transaction, dispatched via transaction.on_commit, Celery beat sweeper, exponential backoff, dead-letter queue with manual retry
Refund integrity
Refunds tied to the original payment reference + currency; cumulative refunds can never exceed cumulative payments for that reference, so other orders' money cannot fund a second refund; provider retries of a FAILED event reprocess exactly once
Platform
Owner-scoped APIs (foreign objects return 404), JWT auth, structured errors with request-ids, throttling, versioned balance caching, audit log, OpenAPI docs
Architecture
flowchart LR
    P[Payment provider] -->|signed webhook| W[Verify + dedup]
    W --> S[Process: atomic posting]
    S --> L[(Ledger<br/>accounts · entries · lines)]
    S --> O[(Transactional outbox)]
    O -->|on_commit| C[Celery worker<br/>receipt · retry · DLQ]
    M[Merchant] -->|JWT| API[Django / DRF read APIs]
    API --> L
Quickstart
Zero-setup local run (SQLite; PostgreSQL + Redis in CI/Docker):
git clone https://github.com/VBecky/webhook-payment-ledger.git
cd webhook-payment-ledger
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo        # demo merchant, id=1, 250.00 ETB sample
.venv/bin/python manage.py runserver
Swagger UI: <http://localhost:8000/api/docs/> · Docker: docker compose up --build (postgres, redis, web, worker, beat)
Signing a webhook
Header: X-Webhook-Signature: t=<unix>,v1=<hmac_sha256(secret, "t." + raw_body)>
(dev secret default: whsec_dev_only_change_me; set WEBHOOK_SIGNING_SECRET).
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
API overview
Base path /api/v1/ · full spec in docs/04-rest-api-specification.md
Method
Endpoint
Description
POST
/auth/register/ · /auth/login/ · /auth/refresh/
Account + JWT auth
GET
/auth/me/
Current merchant
GET/POST/PATCH
/accounts/
Ledger accounts
GET
/accounts/balances/
Cached balances
GET/POST
/journal-entries/
Balanced journal entries
POST
/journal-entries/{id}/reverse/
Reversal entry (corrections)
GET
/ledger-lines/
Individual debit/credit lines
POST
/webhooks/payments/
Signed provider webhook (idempotent)
GET
/webhook-events/
Received events
POST
/webhook-events/{id}/reprocess/
Reprocess a failed event
GET
/outbox-events/ · /outbox-events/dead-letter/
Outbox + dead-letter queue
POST
/outbox-events/{id}/retry/
Manual retry
GET
/audit-logs/
Append-only audit log
GET
/health/live/ · /health/ready/
Health checks
GET
/api/schema/ · /api/docs/
OpenAPI schema + Swagger UI
Configuration
See .env.example. Production settings (config.settings.prod) refuse to boot without secrets and use PostgreSQL + Redis.
Variable
Purpose
DJANGO_SECRET_KEY
Django secret key
WEBHOOK_SIGNING_SECRET
HMAC secret for provider webhooks
POSTGRES_*
PostgreSQL connection
CELERY_BROKER_URL / REDIS_URL
Celery broker + cache
CORS_ALLOWED_ORIGINS
Allowed frontend origins
Project structure
apps/
  core/           shared errors, request-ids, health, throttling
  users/          merchant accounts + JWT auth
  ledger/         accounts, journal entries/lines, balances, reversals
  webhooks/       signature verification, dedup, processing, refunds
  notifications/  transactional outbox + Celery receipt tasks
config/           settings (dev/prod), URLs, Celery app
docs/             spec-first package + traceability matrix
tests/            134 tests incl. adversarial audit round
Testing
.venv/bin/python -m pytest --cov=apps --cov=config
.venv/bin/ruff check .
134 tests, 94% coverage, including an independent adversarial audit round (43 extra tests). The full suite runs in GitHub Actions CI against a PostgreSQL service; locally it runs zero-setup on SQLite.
Documentation
Document
Contents
docs/00-analysis-and-decisions.md
Problem analysis + design decisions
docs/01-srs.md
Software requirements specification
docs/02-system-architecture.md
Architecture + diagrams
docs/03-database-design.md
Schema, constraints, indexes
docs/04-rest-api-specification.md
Full REST API spec
docs/05-testing-qa-spec.md
Testing strategy
docs/06-security-architecture.md
Security design
docs/07-deployment-ops.md
Deployment + operations
docs/requirements-traceability-matrix.md
89 requirements → implementation + test evidence
docs/backend-concepts-matrix.md
Backend concepts coverage map
Scope & next steps
Receipt delivery runs through the transactional outbox, so plugging in a real email/SMS provider is a single task implementation.
One currency per journal entry by design (multi-currency accounts are supported); FX conversion is a natural next step.
Next steps: per-provider signing secrets, balance reconciliation reports, and a provider adapter for a live payment network.

<div align="center">
Bekuma Biranu — Python Backend Developer · Engineering Student at AASTU
Portfolio · LinkedIn · GitHub
More backend systems: Multi-Tenant Task API · Async Document Pipeline · E-commerce Order API
</div>
