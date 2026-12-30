import json
import time
from decimal import Decimal

import pytest
from django.conf import settings
from django.db import IntegrityError, transaction

from apps.ledger.models import Account, JournalEntry
from apps.notifications.models import OutboxEvent
from apps.webhooks.models import WebhookEvent
from apps.webhooks.security import SignatureError, sign_payload, verify_signature
from tests.conftest import payment_payload, post_webhook

pytestmark = pytest.mark.django_db


def revenue_balance(merchant):
    return Account.objects.get(owner=merchant, code="MERCHANT_REVENUE_ETB").cached_balance


def test_valid_payment_webhook_posts_balanced_entry(api, merchant):
    r = post_webhook(api, payment_payload(merchant), idempotency_key="key-1")
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["status"] == "PROCESSED" and body["duplicate"] is False
    assert revenue_balance(merchant) == Decimal("100.00")
    entry = JournalEntry.objects.get()
    assert entry.source_type == "WEBHOOK"
    debits = sum(line.amount for line in entry.lines.all() if line.direction == "DEBIT")
    credits = sum(line.amount for line in entry.lines.all() if line.direction == "CREDIT")
    assert debits == credits == Decimal("100.00")
    event = WebhookEvent.objects.get()
    assert event.journal_entry_id == entry.pk and event.processed_at is not None
    assert OutboxEvent.objects.filter(status="PENDING").count() == 1


def test_invalid_signature_rejected_nothing_stored(api, merchant):
    payload = payment_payload(merchant)
    raw = json.dumps(payload).encode()
    r = api.post("/api/v1/webhooks/payments/", data=raw, content_type="application/json",
                 HTTP_X_WEBHOOK_SIGNATURE=sign_payload(raw, "wrong-secret"))
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_signature"
    assert WebhookEvent.objects.count() == 0
    assert JournalEntry.objects.count() == 0


def test_missing_and_malformed_signature_rejected(api, merchant):
    raw = json.dumps(payment_payload(merchant)).encode()
    assert api.post("/api/v1/webhooks/payments/", data=raw,
                    content_type="application/json").status_code == 401
    r = api.post("/api/v1/webhooks/payments/", data=raw, content_type="application/json",
                 HTTP_X_WEBHOOK_SIGNATURE="garbage")
    assert r.status_code == 401


def test_expired_timestamp_rejected_replay_window(api, merchant):
    old = int(time.time()) - settings.WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS - 60
    r = post_webhook(api, payment_payload(merchant), timestamp=old)
    assert r.status_code == 401
    assert WebhookEvent.objects.count() == 0


def test_future_timestamp_beyond_window_rejected(api, merchant):
    future = int(time.time()) + settings.WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS + 60
    assert post_webhook(api, payment_payload(merchant), timestamp=future).status_code == 401


def test_tampered_body_after_signing_rejected(api, merchant):
    payload = payment_payload(merchant, amount="100.00")
    raw = json.dumps(payload).encode()
    signature = sign_payload(raw, settings.WEBHOOK_SIGNING_SECRET)
    payload["data"]["amount"] = "99999.00"
    tampered = json.dumps(payload).encode()
    r = api.post("/api/v1/webhooks/payments/", data=tampered,
                 content_type="application/json", HTTP_X_WEBHOOK_SIGNATURE=signature)
    assert r.status_code == 401
    assert JournalEntry.objects.count() == 0


def test_signature_unit_roundtrip_and_constant_time_path():
    raw = b'{"id":"evt_x"}'
    header = sign_payload(raw, "s3cret", timestamp=1000)
    assert verify_signature(raw, header, secret="s3cret", now=1100) == 1000
    with pytest.raises(SignatureError):
        verify_signature(raw, header, secret="other", now=1100)
    with pytest.raises(SignatureError):
        verify_signature(raw, header, secret="", now=1100)


def test_duplicate_same_event_id_no_double_posting(api, merchant):
    payload = payment_payload(merchant)
    assert post_webhook(api, payload).status_code == 200
    r = post_webhook(api, payload)
    assert r.status_code == 200
    assert r.json()["duplicate"] is True
    assert JournalEntry.objects.count() == 1
    assert revenue_balance(merchant) == Decimal("100.00")


def test_duplicate_same_idempotency_key_different_event_id(api, merchant):
    first = payment_payload(merchant, event_id="evt_a")
    second = payment_payload(merchant, event_id="evt_b")
    # same key but different payload bytes -> conflict, still no double posting
    assert post_webhook(api, first, idempotency_key="k1").status_code == 200
    r = post_webhook(api, second, idempotency_key="k1")
    assert r.status_code == 409
    assert JournalEntry.objects.count() == 1
    assert revenue_balance(merchant) == Decimal("100.00")


def test_same_key_same_payload_is_duplicate(api, merchant):
    payload = payment_payload(merchant)
    post_webhook(api, payload, idempotency_key="k-same")
    r = post_webhook(api, payload, idempotency_key="k-same")
    assert r.status_code == 200 and r.json()["duplicate"] is True
    assert JournalEntry.objects.count() == 1


def test_idempotency_key_reuse_with_different_amount_conflicts(api, merchant):
    post_webhook(api, payment_payload(merchant, amount="10.00"), idempotency_key="k2")
    r = post_webhook(api, payment_payload(merchant, amount="20.00"), idempotency_key="k2")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "idempotency_conflict"
    assert revenue_balance(merchant) == Decimal("10.00")


def test_unique_constraints_enforce_dedup_at_db_level(api, merchant):
    post_webhook(api, payment_payload(merchant), idempotency_key="db-key")
    event = WebhookEvent.objects.get()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            WebhookEvent.objects.create(
                provider=event.provider, provider_event_id=event.provider_event_id,
                event_type="payment.succeeded", payload={}, payload_hash="x", raw_body="{}")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            WebhookEvent.objects.create(
                provider=event.provider, provider_event_id="evt_other",
                idempotency_key="db-key", event_type="payment.succeeded",
                payload={}, payload_hash="x", raw_body="{}")


def test_refund_webhook_reverses_money(api, merchant):
    post_webhook(api, payment_payload(merchant, event_id="evt_pay", amount="100.00"))
    r = post_webhook(api, payment_payload(
        merchant, event_id="evt_refund", amount="40.00", event_type="refund.succeeded"))
    assert r.status_code == 200, r.content
    assert revenue_balance(merchant) == Decimal("60.00")
    assert JournalEntry.objects.count() == 2


def test_refund_exceeding_balance_fails_without_posting(api, merchant):
    post_webhook(api, payment_payload(merchant, event_id="evt_pay", amount="50.00"))
    r = post_webhook(api, payment_payload(
        merchant, event_id="evt_big_refund", amount="999.00",
        event_type="refund.succeeded"))
    assert r.status_code == 422
    assert r.json()["status"] == "FAILED"
    assert revenue_balance(merchant) == Decimal("50.00")
    assert JournalEntry.objects.count() == 1


def test_payment_failed_event_recorded_no_money_moved(api, merchant):
    r = post_webhook(api, payment_payload(merchant, event_type="payment.failed"))
    assert r.status_code == 200
    assert r.json()["status"] == "IGNORED"
    assert JournalEntry.objects.count() == 0


def test_unknown_merchant_fails_422(api, merchant):
    payload = payment_payload(merchant)
    payload["data"]["merchant_id"] = 999999
    r = post_webhook(api, payload)
    assert r.status_code == 422
    assert WebhookEvent.objects.get().status == "FAILED"


def test_unknown_event_type_fails(api, merchant):
    r = post_webhook(api, payment_payload(merchant, event_type="charge.disputed"))
    assert r.status_code == 422


def test_invalid_json_and_missing_fields(api, merchant):
    raw = b"not json"
    r = api.post("/api/v1/webhooks/payments/", data=raw, content_type="application/json",
                 HTTP_X_WEBHOOK_SIGNATURE=sign_payload(raw, settings.WEBHOOK_SIGNING_SECRET))
    assert r.status_code == 400
    r = post_webhook(api, {"type": "payment.succeeded"})
    assert r.status_code == 400


def test_negative_and_zero_amount_rejected(api, merchant):
    assert post_webhook(api, payment_payload(
        merchant, event_id="evt_neg", amount="-5.00")).status_code == 422
    assert post_webhook(api, payment_payload(
        merchant, event_id="evt_zero", amount="0.00")).status_code == 422
    assert JournalEntry.objects.count() == 0


def test_oversized_body_rejected(api, merchant, settings):
    settings.WEBHOOK_MAX_BODY_BYTES = 10
    r = post_webhook(api, payment_payload(merchant))
    assert r.status_code == 413


def test_failed_event_reprocess_after_fix(auth_api, api, merchant):
    # refund before payment -> FAILED; after payment arrives, reprocess succeeds
    r = post_webhook(api, payment_payload(
        merchant, event_id="evt_refund_first", amount="30.00",
        event_type="refund.succeeded"))
    assert r.status_code == 422
    event_id = r.json()["id"]
    post_webhook(api, payment_payload(merchant, event_id="evt_pay_later", amount="100.00"))
    r = auth_api.post(f"/api/v1/webhook-events/{event_id}/reprocess/")
    assert r.status_code == 200, r.content
    assert r.json()["status"] == "PROCESSED"
    assert revenue_balance(merchant) == Decimal("70.00")
    # reprocessing a processed event is a no-op duplicate
    r = auth_api.post(f"/api/v1/webhook-events/{event_id}/reprocess/")
    assert r.json()["duplicate"] is True
    assert JournalEntry.objects.count() == 2


def test_webhook_events_read_isolation(auth_api, api, merchant, other_user):
    post_webhook(api, payment_payload(merchant))
    assert auth_api.get("/api/v1/webhook-events/").json()["count"] == 1
    assert auth_api.get(
        "/api/v1/webhook-events/?status=PROCESSED").json()["count"] == 1
    api.force_authenticate(other_user)
    assert api.get("/api/v1/webhook-events/").json()["count"] == 0


def test_decimal_amount_precision_through_webhook(api, merchant):
    post_webhook(api, payment_payload(merchant, event_id="evt_a", amount="0.10"))
    post_webhook(api, payment_payload(merchant, event_id="evt_b", amount="0.20"))
    assert revenue_balance(merchant) == Decimal("0.30")


def test_other_currency_creates_separate_system_accounts(api, merchant):
    r = post_webhook(api, payment_payload(merchant, currency="USD", amount="25.00"))
    assert r.status_code == 200
    account = Account.objects.get(owner=merchant, code="MERCHANT_REVENUE_USD")
    assert account.cached_balance == Decimal("25.00")
    assert account.currency == "USD"
