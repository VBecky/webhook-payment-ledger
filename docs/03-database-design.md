# 03 — Database Design

```mermaid
erDiagram
    USER ||--o{ ACCOUNT : owns
    USER ||--o{ JOURNAL_ENTRY : owns
    JOURNAL_ENTRY ||--|{ LEDGER_LINE : contains
    ACCOUNT ||--o{ LEDGER_LINE : "posted to"
    JOURNAL_ENTRY ||--o| JOURNAL_ENTRY : "reversed by"
    USER ||--o{ WEBHOOK_EVENT : "merchant of"
    WEBHOOK_EVENT }o--o| JOURNAL_ENTRY : produces
    USER ||--o{ OUTBOX_EVENT : owns
    USER ||--o{ AUDIT_LOG : actor
```

## Tables & constraints (enforced in DB, not only Python)
- `ledger_account`: unique `(owner, code)`; check
  `allow_negative OR cached_balance >= 0`; index `(owner, type)`.
- `ledger_journalentry`: unique `(owner, reference)`; `reversal_of`
  one-to-one (an entry can be reversed at most once); index
  `(owner, source_type, -posted_at)`.
- `ledger_ledgerline`: check `amount > 0`; index `(account, -created_at)`;
  FKs `PROTECT` so history cannot cascade away.
- `webhooks_webhookevent`: unique `(provider, provider_event_id)`; unique
  `(provider, idempotency_key)` where key not null; index `(status, -received_at)`.
- `notifications_outboxevent`: unique `(event_type, aggregate_type,
  aggregate_id)`; index `(status, available_at)` for the sweeper.
- `core_auditlog`: append-only; indexes on `action`, `created_at`.

## Balance semantics
`cached_balance` is in normal-balance terms: debits increase
ASSET/EXPENSE, credits increase LIABILITY/REVENUE/EQUITY. The service locks
accounts `select_for_update` in ascending id order, validates the entry
balances, checks non-negative rules, then writes entry, lines and cached
balances atomically. `derived_balance()` recomputes from lines; tests assert
cache == derived after mixed payment/refund sequences.
