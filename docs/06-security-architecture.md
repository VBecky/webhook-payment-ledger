# 06 — Security Architecture

## Threats & controls (STRIDE-flavoured)
- **Spoofing (fake webhook)** — HMAC-SHA256 over raw body, secret from env,
  constant-time compare; unsigned/badly-signed requests store nothing.
- **Tampering** — signature covers exact bytes; amount changes after signing
  fail verification (tested). Posted ledger rows immutable in model + API
  (405) + admin (read-only, no add/delete).
- **Replay** — 300s timestamp window + dedup constraints; a replayed valid
  request inside the window is answered as duplicate, no double posting.
- **Repudiation** — raw payload, payload hash, header subset (never the
  signature value), audit log with request-id for money-relevant actions.
- **Information disclosure** — owner-scoped querysets (foreign objects 404),
  staff-only cross-merchant views, balance field read-only via API.
- **Denial of service** — body size cap (256KB), webhook/auth throttling,
  pagination cap, indexed dedup lookups.
- **Elevation** — JWT auth, password validators, prod settings refuse weak
  config (missing secrets), secure cookie/HSTS flags in prod, CORS allowlist
  from env (empty by default).
- **Money integrity** — Decimal-only, balanced-entry invariant, DB check
  constraints as second line of defence, deterministic row locking.

## Secrets
`DJANGO_SECRET_KEY`, `WEBHOOK_SIGNING_SECRET`, DB password via environment
only; `.env.example` holds placeholders; test/dev defaults are labelled
dev-only and prod raises without real values.
