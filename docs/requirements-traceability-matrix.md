# Requirements Traceability Matrix

Status honesty: **VERIFIED** only where an executed passing test asserts the
acceptance criteria (SQLite in-memory, Celery eager — see report for cycles).
**IMPLEMENTED** = code/config exists without adequate executed evidence in this
environment. **DESIGNED** = documented only.

## Counts

- Total: **89** (44 P0, 37 P1, 8 P2)
- VERIFIED: **79** · TESTED: **0** · IMPLEMENTED: **7** · DESIGNED: **3**
- Check: 79+0+7+3 = 89 (audit round added 8 VERIFIED rows, see report)

| ID | Pri | Module | Requirement / acceptance criteria | Test evidence | Status |
|---|---|---|---|---|---|
| AUTH-001 | P0 | users | Register with validated password; password never returned | test_register_login_refresh_me | VERIFIED |
| AUTH-002 | P0 | users | Login returns access+refresh JWT; refresh rotates | test_register_login_refresh_me | VERIFIED |
| AUTH-003 | P0 | users | Weak password and duplicate email rejected 400 | test_register_weak_password_rejected; test_register_duplicate_email_rejected | VERIFIED |
| AUTH-004 | P0 | users | Wrong password / invalid JWT -> 401 structured error | test_login_wrong_password_structured_error; test_invalid_jwt_rejected | VERIFIED |
| AUTH-005 | P1 | users | GET /auth/me/ returns own profile | test_register_login_refresh_me | VERIFIED |
| AUTH-006 | P1 | users | Unauthenticated reads rejected on all private resources | test_unauthenticated_reads_rejected | VERIFIED |
| LED-001 | P0 | ledger | Balanced entry posts; cached balances update atomically | test_balanced_posting_updates_cached_balances | VERIFIED |
| LED-002 | P0 | ledger | Unbalanced entry rejected, nothing written | test_unbalanced_entry_rejected_and_nothing_written | VERIFIED |
| LED-003 | P0 | ledger | Single-line, zero and negative amounts rejected | test_single_line_and_zero_and_negative_amounts_rejected | VERIFIED |
| LED-004 | P0 | ledger | Money is Decimal; floats rejected; 0.10+0.20=0.30 | test_float_money_rejected_decimal_precision_kept | VERIFIED |
| LED-005 | P0 | ledger | Insufficient balance posting blocked per account rule | test_insufficient_balance_blocked | VERIFIED |
| LED-006 | P1 | ledger | allow_negative accounts may go below zero | test_allow_negative_account_can_go_below_zero | VERIFIED |
| LED-007 | P0 | ledger | DB check constraint blocks negative cached balance | test_db_check_constraint_blocks_negative_cached_balance | VERIFIED |
| LED-008 | P0 | ledger | DB check constraint blocks non-positive line amount | test_db_check_constraint_blocks_nonpositive_line | VERIFIED |
| LED-009 | P0 | ledger | Cross-owner accounts in one entry rejected | test_cross_owner_accounts_rejected; test_manual_entry_with_foreign_account_id_rejected | VERIFIED |
| LED-010 | P1 | ledger | Mixed currencies in one entry rejected | test_currency_mismatch_rejected | VERIFIED |
| LED-011 | P0 | ledger | Duplicate entry reference violates unique constraint | test_duplicate_reference_unique_constraint | VERIFIED |
| LED-012 | P0 | ledger | Posted entry/lines immutable (save+delete raise) | test_posted_entry_and_lines_immutable | VERIFIED |
| LED-013 | P0 | ledger | Reversal restores balances; original untouched | test_reversal_restores_balances_and_original_untouched | VERIFIED |
| LED-014 | P0 | ledger | Double reversal and reversing a reversal rejected | test_double_reversal_and_reversing_reversal_rejected | VERIFIED |
| LED-015 | P1 | ledger | Multi-line split entry (cash+fees=revenue) balances | test_multi_line_entry | VERIFIED |
| LED-016 | P0 | ledger | Cached balance always equals derived-from-lines balance | test_balance_never_drifts_after_mixed_sequence | VERIFIED |
| LED-017 | P1 | ledger | Manual entry + reverse via API; PATCH/DELETE 405 | test_manual_entry_api_and_reverse_api | VERIFIED |
| LED-018 | P1 | ledger | Account code unique per owner; staff see all | test_duplicate_account_code_same_owner_rejected; test_staff_sees_all_accounts | VERIFIED |
| LED-019 | P1 | ledger | Balance field read-only via API PATCH | test_account_balance_field_read_only_via_patch | VERIFIED |
| WH-001 | P0 | webhooks | Valid payment webhook posts balanced entry + outbox row | test_valid_payment_webhook_posts_balanced_entry | VERIFIED |
| WH-002 | P0 | webhooks | Invalid signature 401, nothing stored/posted | test_invalid_signature_rejected_nothing_stored | VERIFIED |
| WH-003 | P0 | webhooks | Missing/malformed signature header 401 | test_missing_and_malformed_signature_rejected | VERIFIED |
| WH-004 | P0 | webhooks | Stale timestamp (replay) rejected | test_expired_timestamp_rejected_replay_window | VERIFIED |
| WH-005 | P1 | webhooks | Far-future timestamp rejected | test_future_timestamp_beyond_window_rejected | VERIFIED |
| WH-006 | P0 | webhooks | Tampered body after signing rejected | test_tampered_body_after_signing_rejected | VERIFIED |
| WH-007 | P0 | webhooks | Refund webhook moves money back | test_refund_webhook_reverses_money | VERIFIED |
| WH-008 | P0 | webhooks | Refund exceeding balance FAILED, no posting | test_refund_exceeding_balance_fails_without_posting | VERIFIED |
| WH-009 | P1 | webhooks | payment.failed recorded IGNORED, no money moved | test_payment_failed_event_recorded_no_money_moved | VERIFIED |
| WH-010 | P1 | webhooks | Unknown/inactive merchant and unknown type fail 422 | test_unknown_merchant_fails_422; test_inactive_merchant_rejected; test_unknown_event_type_fails | VERIFIED |
| WH-011 | P1 | webhooks | Invalid JSON / missing id,type / missing data -> 400/422 | test_invalid_json_and_missing_fields; test_missing_data_block_fails | VERIFIED |
| WH-012 | P0 | webhooks | Negative/zero/garbage/float amounts rejected | test_negative_and_zero_amount_rejected; test_amount_garbage_string_rejected; test_amount_as_json_float_rejected | VERIFIED |
| WH-013 | P1 | webhooks | Oversized body 413 | test_oversized_body_rejected | VERIFIED |
| WH-014 | P1 | webhooks | FAILED event reprocessable after cause fixed; PROCESSED reprocess is duplicate no-op | test_failed_event_reprocess_after_fix | VERIFIED |
| WH-015 | P1 | webhooks | Other currency creates separate system accounts; lowercase normalised | test_other_currency_creates_separate_system_accounts; test_lowercase_currency_normalised | VERIFIED |
| WH-016 | P2 | webhooks | Huge amount within Decimal(19,2) handled exactly | test_huge_amount_within_decimal_capacity | VERIFIED |
| IDEM-001 | P0 | webhooks | Duplicate provider event id: no double posting | test_duplicate_same_event_id_no_double_posting | VERIFIED |
| IDEM-002 | P0 | webhooks | Same idempotency key + same payload = duplicate | test_same_key_same_payload_is_duplicate | VERIFIED |
| IDEM-003 | P0 | webhooks | Idempotency key reuse with different payload 409 | test_idempotency_key_reuse_with_different_amount_conflicts; test_duplicate_same_idempotency_key_different_event_id | VERIFIED |
| IDEM-004 | P0 | webhooks | Unique constraints enforce dedup at DB level | test_unique_constraints_enforce_dedup_at_db_level | VERIFIED |
| IDEM-005 | P0 | webhooks | Lost insert race (IntegrityError) answered from winner row | test_race_branch_integrity_error_returns_existing | VERIFIED |
| IDEM-006 | P0 | webhooks | Duplicate refund does not double-debit | test_duplicate_refund_no_double_debit | VERIFIED |
| IDEM-007 | P1 | notifications | Outbox enqueue dedupes per journal entry | test_enqueue_receipt_dedupes_per_entry | VERIFIED |
| OUT-001 | P0 | notifications | Outbox row created in payment transaction | test_outbox_created_with_payment | VERIFIED |
| OUT-002 | P0 | notifications | Dispatch on commit (eager) publishes receipt | test_outbox_dispatch_on_commit_publishes | VERIFIED |
| OUT-003 | P0 | notifications | Delivery idempotent: published row never re-sent | test_delivery_is_idempotent | VERIFIED |
| OUT-004 | P0 | notifications | Failures retry with growing backoff, then dead-letter + audit | test_failed_delivery_retries_with_backoff_then_dead_letters | VERIFIED |
| OUT-005 | P1 | notifications | Celery task executes (eager) and reports status | test_celery_task_eager_execution | VERIFIED |
| OUT-006 | P1 | notifications | Beat sweeper dispatches due rows, skips future rows | test_beat_sweeper_dispatches_due_rows; test_beat_sweeper_skips_future_rows | VERIFIED |
| OUT-007 | P1 | notifications | Dead-letter API + manual retry resets budget | test_outbox_api_dead_letter_and_manual_retry | VERIFIED |
| SEC-001 | P0 | core | Owner isolation: foreign objects 404 / empty lists | test_account_create_and_isolation; test_ledger_lines_api_isolation; test_webhook_events_read_isolation; test_outbox_isolation; test_other_user_cannot_reverse_or_reprocess | VERIFIED |
| SEC-002 | P1 | core | Staff can read/reprocess across merchants | test_staff_can_reprocess_others_event; test_staff_sees_all_accounts | VERIFIED |
| SEC-003 | P0 | webhooks | Signature value/secret never stored in headers subset | test_raw_payload_stored_but_signature_value_not_stored | VERIFIED |
| SEC-004 | P1 | core | Security headers present (nosniff, frame options) | test_security_headers_present | VERIFIED |
| SEC-005 | P1 | webhooks | Old secret after rotation fails closed | test_webhook_signature_with_wrong_secret_env_rotation | VERIFIED |
| SEC-006 | P1 | core | Webhook/auth throttling configured | - (rates in settings; not load-tested) | IMPLEMENTED |
| SEC-007 | P1 | config | Prod settings refuse boot without secrets; secure flags | - (config/settings/prod.py) | IMPLEMENTED |
| SEC-008 | P2 | config | CORS allowlist from env, empty by default | - (settings) | IMPLEMENTED |
| API-001 | P1 | core | Pagination, page_size capped at 100 | test_pagination_search_ordering_filter; test_page_size_capped_at_100 | VERIFIED |
| API-002 | P1 | core | Search/filter/ordering on accounts, entries, events | test_pagination_search_ordering_filter; test_entry_reference_search_and_source_filter | VERIFIED |
| API-003 | P1 | core | Structured error envelope with request_id | test_login_wrong_password_structured_error | VERIFIED |
| API-004 | P1 | core | Request-id echoed/generated on responses | test_request_id_header_echoed | VERIFIED |
| API-005 | P1 | core | OpenAPI schema + Swagger UI served | test_openapi_schema_and_docs | VERIFIED |
| API-006 | P1 | core | Health live/ready endpoints | test_health_endpoints | VERIFIED |
| API-007 | P1 | core | Audit log owner-scoped, filterable | test_audit_log_visible_to_owner_only | VERIFIED |
| API-008 | P2 | ledger | Balances summary cached with version invalidation on posting | test_balances_cache_and_invalidation | VERIFIED |
| NFR-001 | P1 | ledger | Journal-entry list query count bounded (no N+1) | test_journal_entry_list_query_count_bounded | VERIFIED |
| NFR-002 | P0 | ledger | select_for_update locking in deterministic id order | - (code; SQLite cannot prove PG blocking) | IMPLEMENTED |
| NFR-003 | P1 | config | PostgreSQL prod/compose config; Redis broker+cache config | - (not run: no Docker/PG/Redis on build machine) | IMPLEMENTED |
| NFR-004 | P1 | ops | Dockerfile + compose (web/worker/beat/pg/redis) | - (files present, not built) | IMPLEMENTED |
| NFR-005 | P1 | ops | GitHub Actions CI workflow | - (file present, not run on GitHub) | IMPLEMENTED |
| NFR-006 | P2 | ops | Admin registrations incl. read-only ledger/webhook/audit | test_admin_registrations | VERIFIED |
| NFR-007 | P2 | ledger | seed_demo command idempotent | test_seed_demo_command_idempotent | VERIFIED |
| NFR-008 | P2 | ops | Metrics/tracing + backup restore drill | docs/07 runbook only | DESIGNED |
| NFR-009 | P2 | webhooks | Multi-provider secrets / FX conversion | out of scope, docs/00 | DESIGNED |
| NFR-010 | P2 | core | Full-text search / presigned file storage | not relevant to ledger domain | DESIGNED |

| WH-017 | P0 | webhooks | Refund tied to original payment reference+currency; cumulative refunds ≤ payments; unknown reference rejected | test_second_refund_same_reference_cannot_exceed_original; test_partial_refunds_cumulative_cap; test_refund_unknown_reference_rejected; test_refund_currency_mismatch_with_original_rejected | VERIFIED |
| IDEM-008 | P0 | webhooks | Provider retry of FAILED/RECEIVED event reprocesses exactly once; PROCESSED duplicate stays no-op | test_provider_retry_of_failed_event_reprocesses; test_webhook_event_stuck_processing_recovered_on_retry | VERIFIED |
| LED-020 | P0 | ledger | Canonical money only: >2dp/scientific/underscore/NaN/Infinity/overflow rejected, never silently rounded | test_to_money_rejects_noncanonical; test_webhook_three_decimal_amount_rejected | VERIFIED |
| LED-021 | P0 | ledger | Queryset update/delete/bulk_update cannot mutate journal, lines, or audit log | test_queryset_update_delete_cannot_mutate_journal; test_audit_log_queryset_immutable | VERIFIED |
| SEC-009 | P0 | webhooks | Malformed payload shapes + overlong ids/keys fail 400/422, never 500; duplicate signature parts fail closed | test_malformed_payload_shapes_no_500; test_overlong_ids_rejected_not_500; test_signature_uppercase_hex_and_duplicate_parts | VERIFIED |
| SEC-010 | P1 | ledger | Account type/currency/code immutable after creation; allow_negative flip guarded | test_account_type_currency_immutable_after_creation; test_account_allow_negative_flip_no_500 | VERIFIED |
| OUT-008 | P0 | notifications | Duplicate publish before available_at burns no attempt; operator retry forces | test_outbox_not_attempted_before_available_at; test_outbox_retry_endpoint_forces_dead_letter_only | VERIFIED |
| API-009 | P1 | ledger | Balances cache fresh after account create and (staff) after merchant posting; manual entries cannot squat wh: references | test_balances_cache_fresh_after_account_create; test_staff_balances_fresh_after_merchant_posting; test_manual_entry_cannot_squat_webhook_reference | VERIFIED |
