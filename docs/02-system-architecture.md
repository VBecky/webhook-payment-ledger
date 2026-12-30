# 02 — System Architecture

```mermaid
flowchart LR
    P[Simulated payment provider] -->|HMAC-signed webhook| W[Webhook view<br/>size cap, verify, dedup insert]
    W --> S[Processing service<br/>state machine]
    S -->|atomic + select_for_update| L[(PostgreSQL<br/>accounts, entries, lines)]
    S -->|same transaction| O[(OutboxEvent)]
    O -->|on_commit dispatch| C[Celery worker]
    B[Celery beat sweeper] -->|due PENDING/FAILED| C
    C -->|receipt / retry / DLQ| O
    M[Merchant] -->|JWT| API[DRF read/write APIs]
    API --> L
    API -->|versioned cache| R[(Redis cache<br/>locmem locally)]
```

## Components
- `apps/users` — custom user, JWT auth endpoints.
- `apps/ledger` — Account/JournalEntry/LedgerLine, posting & reversal
  service (the only money-movement path), seed command.
- `apps/webhooks` — signature verification, ingestion view, processing
  state machine (RECEIVED→PROCESSING→PROCESSED/FAILED/IGNORED).
- `apps/notifications` — outbox model, idempotent delivery, Celery tasks,
  beat sweeper, dead-letter API.
- `apps/core` — request-id middleware, structured errors, pagination,
  health, append-only audit log.

## Consistency story
One DB transaction covers: webhook state change, journal entry + lines,
cached-balance updates, outbox row, audit row. Celery dispatch happens in
`transaction.on_commit`; if the process dies before dispatch, the beat
sweeper finds the due PENDING row. Delivery itself is idempotent, so
at-least-once dispatch cannot double-send.
