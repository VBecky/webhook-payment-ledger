"""Independent audit round: adversarial tests. Each asserts the SAFE behaviour."""
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.ledger.models import Account, ImmutableLedgerError, JournalEntry, LedgerLine
from apps.ledger.services import LedgerError, post_entry, to_money
from apps.notifications.models import OutboxEvent
from apps.notifications.services import deliver_outbox
from apps.webhooks.models import WebhookEvent
from apps.webhooks.security import sign_payload
from tests.conftest import payment_payload, post_webhook

pytestmark = pytest.mark.django_db


def revenue(merchant, currency="ETB"):
    return Account.objects.get(owner=merchant, code=f"MERCHANT_REVENUE_{currency}")


# --- refund integrity -------------------------------------------------------
def test_second_refund_same_reference_cannot_exceed_original(api, merchant):
    # Two payments of 100 (refs order-1, order-2): revenue 200.
    assert post_webhook(api, payment_payload(merchant, event_id="p1")).status_code == 200
    assert post_webhook(api, payment_payload(
        merchant, event_id="p2", reference="order-2")).status_code == 200
    # Refund order-1 fully, then refund order-1 AGAIN under a new event id.
    assert post_webhook(api, payment_payload(
        merchant, event_id="r1", event_type="refund.succeeded")).status_code == 200
    r = post_webhook(api, payment_payload(
        merchant, event_id="r2", event_type="refund.succeeded"))
    assert r.status_code == 422, r.content
    assert revenue(merchant).cached_balance == Decimal("100.00")


def test_partial_refunds_cumulative_cap(api, merchant):
    assert post_webhook(api, payment_payload(merchant, event_id="p1")).status_code == 200
    for eid, amt in (("r1", "60.00"), ("r2", "40.00")):
        assert post_webhook(api, payment_payload(
            merchant, event_id=eid, amount=amt,
            event_type="refund.succeeded")).status_code == 200
    r = post_webhook(api, payment_payload(
        merchant, event_id="r3", amount="0.01", event_type="refund.succeeded"))
    assert r.status_code == 422
    assert revenue(merchant).cached_balance == Decimal("0.00")


def test_refund_unknown_reference_rejected(api, merchant):
    assert post_webhook(api, payment_payload(merchant, event_id="p1")).status_code == 200
    r = post_webhook(api, payment_payload(
        merchant, event_id="r1", amount="10.00", reference="no-such-order",
        event_type="refund.succeeded"))
    assert r.status_code == 422
    assert revenue(merchant).cached_balance == Decimal("100.00")


def test_refund_currency_mismatch_with_original_rejected(api, merchant):
    assert post_webhook(api, payment_payload(merchant, event_id="p1")).status_code == 200
    assert post_webhook(api, payment_payload(
        merchant, event_id="p2", currency="USD", reference="order-usd")).status_code == 200
    r = post_webhook(api, payment_payload(
        merchant, event_id="r1", amount="10.00", currency="USD",
        event_type="refund.succeeded"))  # reference defaults order-1 (ETB)
    assert r.status_code == 422


# --- duplicate delivery of FAILED event -------------------------------------
def test_provider_retry_of_failed_event_reprocesses(api, merchant):
    refund = payment_payload(merchant, event_id="r1", amount="30.00",
                             event_type="refund.succeeded")
    assert post_webhook(api, refund).status_code == 422  # no payment yet
    assert post_webhook(api, payment_payload(merchant, event_id="p1")).status_code == 200
    r = post_webhook(api, refund)  # provider retry, identical bytes
    assert r.status_code == 200, r.content
    assert r.json()["status"] == "PROCESSED"
    assert revenue(merchant).cached_balance == Decimal("70.00")
    # and a third delivery is a true duplicate, no double debit
    r = post_webhook(api, refund)
    assert r.json()["duplicate"] is True
    assert revenue(merchant).cached_balance == Decimal("70.00")


# --- malformed payload shapes must not 500 ----------------------------------
@pytest.mark.parametrize("mutate", [
    lambda p: p.update(data=["not", "a", "dict"]),
    lambda p: p.update(data="string"),
    lambda p: p.update(id={"nested": 1}),
    lambda p: p.update(type=["payment.succeeded"]),
    lambda p: p["data"].update(merchant_id=[1, 2]),
    lambda p: p["data"].update(amount={"value": "10"}),
    lambda p: p["data"].update(currency=123),
    lambda p: p["data"].update(reference={"x": 1}),
])
def test_malformed_payload_shapes_no_500(api, merchant, mutate):
    payload = payment_payload(merchant)
    mutate(payload)
    r = post_webhook(api, payload)
    assert r.status_code in (400, 422), (r.status_code, r.content)
    assert JournalEntry.objects.count() == 0


def test_overlong_ids_rejected_not_500(api, merchant):
    r = post_webhook(api, payment_payload(merchant, event_id="e" * 500))
    assert r.status_code == 400
    r = post_webhook(api, payment_payload(merchant, event_id="ok1"),
                     idempotency_key="k" * 500)
    assert r.status_code == 400
    assert JournalEntry.objects.count() == 0


# --- money parsing ------------------------------------------------------------
@pytest.mark.parametrize("bad", ["10.005", "0.001", "1e2", "1_000.00", "NaN",
                                 "Infinity", "+10.00", "10.", ".50", " 10.00 ",
                                 "99999999999999999999999999.99", True, None, [1]])
def test_to_money_rejects_noncanonical(bad):
    with pytest.raises(LedgerError):
        to_money(bad)


def test_to_money_accepts_canonical():
    assert to_money("10.50") == Decimal("10.50")
    assert to_money(10) == Decimal("10.00")
    assert to_money(Decimal("0.01")) == Decimal("0.01")


def test_webhook_three_decimal_amount_rejected(api, merchant):
    r = post_webhook(api, payment_payload(merchant, amount="10.005"))
    assert r.status_code == 422
    assert JournalEntry.objects.count() == 0


def test_webhook_nonalpha_currency_rejected(api, merchant):
    r = post_webhook(api, payment_payload(merchant, currency="12$"))
    assert r.status_code == 422
    assert not Account.objects.filter(currency="12$").exists()


# --- immutability bypasses ----------------------------------------------------
def _posted(merchant):
    cash = Account.objects.create(owner=merchant, code="CASH", name="Cash",
                                  type=Account.Type.ASSET)
    rev = Account.objects.create(owner=merchant, code="REV", name="Rev",
                                 type=Account.Type.REVENUE)
    entry = post_entry(owner=merchant, reference="e1", lines=[
        (cash, "DEBIT", "50.00"), (rev, "CREDIT", "50.00")])
    return cash, rev, entry


def test_queryset_update_delete_cannot_mutate_journal(merchant):
    _, _, entry = _posted(merchant)
    with pytest.raises(ImmutableLedgerError):
        JournalEntry.objects.filter(pk=entry.pk).update(description="tampered")
    with pytest.raises(ImmutableLedgerError):
        JournalEntry.objects.filter(pk=entry.pk).delete()
    with pytest.raises(ImmutableLedgerError):
        LedgerLine.objects.filter(entry=entry).update(amount=Decimal("1.00"))
    with pytest.raises(ImmutableLedgerError):
        LedgerLine.objects.filter(entry=entry).delete()
    entry.refresh_from_db()
    assert entry.description != "tampered"


def test_audit_log_queryset_immutable(api, merchant):
    post_webhook(api, payment_payload(merchant))
    from apps.core.models import AuditLog, ImmutableAuditError
    assert AuditLog.objects.exists()
    with pytest.raises(ImmutableAuditError):
        AuditLog.objects.all().update(action="tampered")
    with pytest.raises(ImmutableAuditError):
        AuditLog.objects.all().delete()


# --- account mutation semantics ----------------------------------------------
def test_account_type_currency_immutable_after_creation(auth_api, merchant):
    cash, _, _ = _posted(merchant)
    r = auth_api.patch(f"/api/v1/accounts/{cash.pk}/",
                       {"type": "REVENUE", "currency": "USD"}, format="json")
    assert r.status_code == 400, r.content
    cash.refresh_from_db()
    assert cash.type == "ASSET" and cash.currency == "ETB"


def test_account_allow_negative_flip_no_500(auth_api, merchant):
    cash, rev, _ = _posted(merchant)
    # spend cash down via reversal-free path: debit rev / credit cash 50 -> cash 0
    post_entry(owner=merchant, reference="e2", lines=[
        (rev, "DEBIT", "50.00"), (cash, "CREDIT", "50.00")])
    acct = Account.objects.create(owner=merchant, code="NEG", name="Neg",
                                  type=Account.Type.ASSET, allow_negative=True)
    # make acct negative: fund rev, then debit rev / credit acct
    post_entry(owner=merchant, reference="e4", lines=[
        (cash, "DEBIT", "10.00"), (rev, "CREDIT", "10.00")])
    post_entry(owner=merchant, reference="e5", lines=[
        (rev, "DEBIT", "10.00"), (acct, "CREDIT", "10.00")])
    acct.refresh_from_db()
    assert acct.cached_balance == Decimal("-10.00")
    r = auth_api.patch(f"/api/v1/accounts/{acct.pk}/",
                       {"allow_negative": False}, format="json")
    assert r.status_code == 400, r.content


# --- cache staleness ------------------------------------------------------------
def test_balances_cache_fresh_after_account_create(auth_api, merchant):
    cache.clear()
    r1 = auth_api.get("/api/v1/accounts/balances/")
    assert r1.json()["accounts"] == []
    auth_api.post("/api/v1/accounts/",
                  {"code": "CASH", "name": "Cash", "type": "ASSET"}, format="json")
    r2 = auth_api.get("/api/v1/accounts/balances/")
    assert [a["code"] for a in r2.json()["accounts"]] == ["CASH"]


def test_staff_balances_fresh_after_merchant_posting(
        api, merchant, staff, django_capture_on_commit_callbacks):
    cache.clear()
    api.force_authenticate(staff)
    assert api.get("/api/v1/accounts/balances/").json()["accounts"] == []
    api.force_authenticate(None)
    with django_capture_on_commit_callbacks(execute=True):
        assert post_webhook(api, payment_payload(merchant)).status_code == 200
    api.force_authenticate(staff)
    codes = [a["code"] for a in
             api.get("/api/v1/accounts/balances/").json()["accounts"]]
    assert "MERCHANT_REVENUE_ETB" in codes


# --- outbox backoff respect ------------------------------------------------------
def test_outbox_not_attempted_before_available_at(
        api, merchant, django_capture_on_commit_callbacks):
    payload = payment_payload(merchant, customer_email="x@fail.test")
    with django_capture_on_commit_callbacks(execute=True):
        assert post_webhook(api, payload).status_code == 200
    event = OutboxEvent.objects.get()
    # eager dispatch already attempted once and scheduled backoff
    assert event.status == "FAILED" and event.attempts == 1
    assert event.available_at > timezone.now()
    again = deliver_outbox(event.pk)  # duplicate publish arrives early
    assert again.attempts == 1 and again.status == "FAILED"
    # after backoff elapses it attempts again
    OutboxEvent.objects.filter(pk=event.pk).update(
        available_at=timezone.now() - timedelta(seconds=1))
    again = deliver_outbox(event.pk)
    assert again.attempts == 2


def test_outbox_retry_endpoint_forces_dead_letter_only(
        api, merchant, auth_api, django_capture_on_commit_callbacks):
    payload = payment_payload(merchant, customer_email="x@fail.test")
    with django_capture_on_commit_callbacks(execute=True):
        post_webhook(api, payload)
    event = OutboxEvent.objects.get()
    # manual retry of a FAILED (not dead-letter) row is an operator force: allowed
    r = auth_api.post(f"/api/v1/outbox-events/{event.pk}/retry/")
    assert r.status_code == 200
    event.refresh_from_db()
    assert event.attempts == 2


# --- signature variants ------------------------------------------------------------
def test_signature_uppercase_hex_and_duplicate_parts(api, merchant):
    payload = payment_payload(merchant)
    raw = json.dumps(payload).encode()
    good = sign_payload(raw, settings.WEBHOOK_SIGNING_SECRET)
    t, v1 = good.split(",")
    # uppercase hex must fail closed (canonical form only) OR be accepted
    # consistently -- assert it does not 500 and money moves at most once
    r = api.post("/api/v1/webhooks/payments/", data=raw,
                 content_type="application/json",
                 HTTP_X_WEBHOOK_SIGNATURE=f"{t},{v1.upper().replace('V1=', 'v1=')}")
    assert r.status_code in (200, 401)
    # duplicate t parts: last-wins ambiguity must not verify a forged ts
    forged = f"t=1,{good}"
    r2 = api.post("/api/v1/webhooks/payments/", data=raw,
                  content_type="application/json",
                  HTTP_X_WEBHOOK_SIGNATURE=forged)
    assert r2.status_code == 401
    assert JournalEntry.objects.count() <= 1


def test_signature_timestamp_boundary(api, merchant):
    import time
    payload = payment_payload(merchant)
    now = int(time.time())
    r = post_webhook(api, payload, timestamp=now - 300)
    assert r.status_code == 200  # exactly at tolerance: accepted
    payload2 = payment_payload(merchant, event_id="evt_2", reference="order-2")
    r = post_webhook(api, payload2, timestamp=now - 301)
    assert r.status_code == 401


# --- reference namespace collision --------------------------------------------------
def test_manual_entry_cannot_squat_webhook_reference(auth_api, merchant, api):
    cash = Account.objects.create(owner=merchant, code="CASH", name="Cash",
                                  type=Account.Type.ASSET)
    rev = Account.objects.create(owner=merchant, code="REV", name="Rev",
                                 type=Account.Type.REVENUE)
    r = auth_api.post("/api/v1/journal-entries/", {
        "reference": "wh:simulatedpay:evt_1",
        "lines": [{"account": cash.pk, "direction": "DEBIT", "amount": "1.00"},
                  {"account": rev.pk, "direction": "CREDIT", "amount": "1.00"}],
    }, format="json")
    assert r.status_code == 400, r.content
    # webhook then posts normally
    assert post_webhook(api, payment_payload(merchant)).status_code == 200
    assert revenue(merchant).cached_balance == Decimal("100.00")


def test_webhook_event_stuck_processing_recovered_on_retry(api, merchant):
    payload = payment_payload(merchant)
    assert post_webhook(api, payload).status_code == 200
    # simulate crash-after-insert for a second event: RECEIVED, never processed
    raw = json.dumps(payment_payload(merchant, event_id="evt_stuck",
                                     reference="order-9")).encode()
    WebhookEvent.objects.create(
        provider=settings.WEBHOOK_PROVIDER_NAME, provider_event_id="evt_stuck",
        event_type="payment.succeeded", payload=json.loads(raw),
        payload_hash=__import__("hashlib").sha256(raw).hexdigest(),
        raw_body=raw.decode(), status="RECEIVED")
    r = api.post("/api/v1/webhooks/payments/", data=raw,
                 content_type="application/json",
                 HTTP_X_WEBHOOK_SIGNATURE=sign_payload(
                     raw, settings.WEBHOOK_SIGNING_SECRET))
    assert r.status_code == 200 and r.json()["status"] == "PROCESSED"
    assert revenue(merchant).cached_balance == Decimal("200.00")
