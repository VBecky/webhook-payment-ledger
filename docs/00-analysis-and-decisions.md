# 00 — Analysis & Decisions

## Problem
Payment providers deliver webhooks at-least-once: retries, duplicates and
out-of-order events are normal. A naive handler that credits a balance on
every delivery double-counts money. This project shows the production
pattern: verify, deduplicate, post to an immutable double-entry ledger
exactly once, and notify asynchronously without losing the notification.

## Users
- **Merchant/operator** — registers, owns ledger accounts, reads balances,
  entries, webhook events, outbox/dead-letter rows and audit logs.
- **Payment provider (simulated)** — sends HMAC-signed webhooks; no account.
- **Staff** — read/reprocess across merchants for support.

## Key decisions
| # | Decision | Why | Alternative rejected |
|---|----------|-----|----------------------|
| D1 | Double-entry journal + lines, never a bare balance mutation | Every balance is explainable and reversible | `balance += amount` (unauditable) |
| D2 | Cached balance updated in the same transaction as lines | Fast reads, provably equal to derived balance (tested) | Derive on every read (slow); async cache (drift) |
| D3 | Dedup by DB unique constraints (provider event id, idempotency key) | Race-safe; the database arbitrates concurrent duplicates | Check-then-insert in Python (race window) |
| D4 | HMAC-SHA256 over `timestamp.raw_body`, 300s tolerance, constant-time compare | Authenticity + replay resistance, Stripe-style | Shared-secret header only (replayable) |
| D5 | `select_for_update` on accounts in ascending-id order | No lost updates, no deadlocks between opposite postings | Locking in payload order (deadlock-prone) |
| D6 | Transactional outbox + `on_commit` dispatch + beat sweeper | Notification cannot be lost or sent for a rolled-back posting | `task.delay()` inside the transaction |
| D7 | Posted entries immutable; corrections are reversal entries | Audit trail matches accounting practice | Editing/deleting rows |
| D8 | Money is `Decimal`/string end-to-end; JSON floats rejected | No binary-float rounding in money | Float amounts |
| D9 | Synchronous webhook processing, async notification | Provider gets a truthful status; slow work leaves the request | Queue everything (provider can't tell failure) |
| D10 | SQLite for local tests, PostgreSQL in compose/prod settings | Honest local verification; locking semantics target Postgres | Claiming Postgres behaviour from SQLite |

## Scope boundaries
Simulated provider only (no real payment network), single currency per entry
(no FX conversion), receipt delivery simulated (no SMTP), not deployed.
