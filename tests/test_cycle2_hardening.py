"""Cycle-2 hardening: negative, security, edge, race-branch, query-count tests."""
import json
from decimal import Decimal

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.ledger.models import Account, JournalEntry, LedgerLine
from apps.ledger.services import derived_balance, get_or_create_system_accounts, post_entry
from apps.webhooks.models import WebhookEvent
from apps.webhooks.views import PaymentWebhookView
from tests.conftest import payment_payload, post_webhook

pytestmark = pytest.mark.django_db
D, C = LedgerLine.Direction.DEBIT, LedgerLine.Direction.CREDIT


def test_race_branch_integrity_error_returns_existing(api, merchant, monkeypatch):
    """Simulate losing the concurrent-insert race: first dedup lookup misses,
    insert hits the unique constraint, view must answer from winner's row."""
    payload = payment_payload(merchant)
    assert post_webhook(api, payload).status_code == 200
    real = PaymentWebhookView._find_existing
    calls = {"n": 0}

    def flaky(provider, event_id, key):
        calls["n"] += 1
        if calls["n"] == 1:
            return None
        return real(provider, event_id, key)

    monkeypatch.setattr(PaymentWebhookView, "_find_existing", staticmethod(flaky))
    r = post_webhook(api, payload)
    assert r.status_code == 200 and r.json()["duplicate"] is True
    assert JournalEntry.objects.count() == 1


def test_amount_as_json_float_rejected(api, merchant):
    payload = payment_payload(merchant)
    payload["data"]["amount"] = 10.5  # JSON number -> Python float -> rejected
    r = post_webhook(api, payload)
    assert r.status_code == 422
    assert JournalEntry.objects.count() == 0


def test_amount_as_json_int_accepted(api, merchant):
    payload = payment_payload(merchant)
    payload["data"]["amount"] = 42
    assert post_webhook(api, payload).status_code == 200
    assert Account.objects.get(code="MERCHANT_REVENUE_ETB").cached_balance == Decimal("42.00")


def test_amount_garbage_string_rejected(api, merchant):
    r = post_webhook(api, payment_payload(merchant, amount="lots"))
    assert r.status_code == 422


def test_huge_amount_within_decimal_capacity(api, merchant):
    r = post_webhook(api, payment_payload(merchant, amount="999999999999.99"))
    assert r.status_code == 200
    assert Account.objects.get(
        code="MERCHANT_REVENUE_ETB").cached_balance == Decimal("999999999999.99")


def test_missing_data_block_fails(api, merchant):
    r = post_webhook(api, {"id": "evt_nodata", "type": "payment.succeeded"})
    assert r.status_code == 422


def test_inactive_merchant_rejected(api, merchant):
    merchant.is_active = False
    merchant.save()
    assert post_webhook(api, payment_payload(merchant)).status_code == 422


def test_lowercase_currency_normalised(api, merchant):
    r = post_webhook(api, payment_payload(merchant, currency="usd"))
    assert r.status_code == 200
    assert Account.objects.filter(code="MERCHANT_REVENUE_USD").exists()


def test_bad_currency_rejected(api, merchant):
    assert post_webhook(api, payment_payload(merchant, currency="DOLLAR")).status_code == 422


def test_webhook_get_method_not_allowed(api):
    assert api.get("/api/v1/webhooks/payments/").status_code == 405


def test_raw_payload_stored_but_signature_value_not_stored(api, merchant):
    post_webhook(api, payment_payload(merchant), idempotency_key="hdr-key")
    event = WebhookEvent.objects.get()
    assert json.loads(event.raw_body)["id"] == "evt_1"
    assert event.headers["x-webhook-signature-present"] is True
    assert settings.WEBHOOK_SIGNING_SECRET not in json.dumps(event.headers)
    assert "v1=" not in json.dumps(event.headers)


def test_duplicate_refund_no_double_debit(api, merchant):
    post_webhook(api, payment_payload(merchant, event_id="p1", amount="100.00"))
    refund = payment_payload(merchant, event_id="r1", amount="100.00",
                             event_type="refund.succeeded")
    assert post_webhook(api, refund).status_code == 200
    r = post_webhook(api, refund)
    assert r.json()["duplicate"] is True
    assert Account.objects.get(code="MERCHANT_REVENUE_ETB").cached_balance == Decimal("0.00")
    assert JournalEntry.objects.count() == 2


def test_balance_never_drifts_after_mixed_sequence(api, merchant):
    for i, amount in enumerate(["10.00", "0.01", "999.99", "5.50"]):
        post_webhook(api, payment_payload(merchant, event_id=f"p{i}", amount=amount))
    post_webhook(api, payment_payload(merchant, event_id="r", amount="15.50",
                                      event_type="refund.succeeded"))
    for account in Account.objects.filter(owner=merchant):
        assert derived_balance(account) == account.cached_balance
    assert Account.objects.get(code="MERCHANT_REVENUE_ETB").cached_balance == Decimal("1000.00")


def test_invalid_jwt_rejected(api):
    api.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")
    assert api.get("/api/v1/accounts/").status_code == 401


def test_account_balance_field_read_only_via_patch(auth_api, merchant):
    account = Account.objects.create(owner=merchant, code="CASH", name="Cash", type="ASSET")
    r = auth_api.patch(f"/api/v1/accounts/{account.pk}/",
                       {"balance": "1000000.00", "cached_balance": "1000000.00"},
                       format="json")
    assert r.status_code == 200
    account.refresh_from_db()
    assert account.cached_balance == Decimal("0.00")


def test_other_user_cannot_reverse_or_reprocess(auth_api, api, merchant, other_user):
    post_webhook(api, payment_payload(merchant))
    entry = JournalEntry.objects.get()
    event = WebhookEvent.objects.get()
    api.force_authenticate(other_user)
    assert api.post(f"/api/v1/journal-entries/{entry.pk}/reverse/",
                    {"reference": "evil"}, format="json").status_code == 404
    assert api.post(f"/api/v1/webhook-events/{event.pk}/reprocess/").status_code == 404


def test_staff_can_reprocess_others_event(api, staff, merchant):
    payload = payment_payload(merchant, event_type="refund.succeeded", amount="10.00")
    r = post_webhook(api, payload)
    assert r.status_code == 422
    post_webhook(api, payment_payload(merchant, event_id="pay", amount="50.00"))
    api.force_authenticate(staff)
    r = api.post(f"/api/v1/webhook-events/{r.json()['id']}/reprocess/")
    assert r.status_code == 200 and r.json()["status"] == "PROCESSED"


def test_page_size_capped_at_100(auth_api, merchant):
    Account.objects.bulk_create([
        Account(owner=merchant, code=f"A{i:03d}", name="x", type="ASSET")
        for i in range(105)])
    r = auth_api.get("/api/v1/accounts/?page_size=1000")
    assert len(r.json()["results"]) == 100
    assert r.json()["count"] == 105


def test_journal_entry_list_query_count_bounded(auth_api, merchant):
    clearing, revenue = get_or_create_system_accounts(merchant)
    for i in range(10):
        post_entry(owner=merchant, reference=f"q{i}",
                   lines=[(clearing, D, "1.00"), (revenue, C, "1.00")])
    with CaptureQueriesContext(connection) as ctx:
        r = auth_api.get("/api/v1/journal-entries/?page_size=10")
    assert r.status_code == 200
    assert len(r.json()["results"]) == 10
    # count + entries + prefetched lines/accounts + reversal: bounded, no N+1
    assert len(ctx.captured_queries) <= 6, [q["sql"] for q in ctx.captured_queries]


def test_security_headers_present(api):
    r = api.get("/api/v1/health/live/")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") in {"DENY", "SAMEORIGIN"}


def test_seed_demo_command_idempotent(db):
    call_command("seed_demo")
    call_command("seed_demo")
    assert JournalEntry.objects.filter(reference="seed:demo-payment").count() == 1
    assert Account.objects.get(code="MERCHANT_REVENUE_ETB").cached_balance == Decimal("250.00")


def test_admin_registrations():
    from django.contrib import admin

    from apps.core.models import AuditLog
    from apps.notifications.models import OutboxEvent
    for model in [Account, JournalEntry, WebhookEvent, OutboxEvent, AuditLog]:
        assert model in admin.site._registry


def test_manual_entry_with_foreign_account_id_rejected(auth_api, merchant, other_user):
    clearing, _ = get_or_create_system_accounts(merchant)
    foreign = Account.objects.create(owner=other_user, code="F", name="F", type="REVENUE")
    r = auth_api.post("/api/v1/journal-entries/", {
        "reference": "evil-1",
        "lines": [{"account": clearing.pk, "direction": "DEBIT", "amount": "1.00"},
                  {"account": foreign.pk, "direction": "CREDIT", "amount": "1.00"}]},
        format="json")
    assert r.status_code == 400
    assert JournalEntry.objects.count() == 0


def test_webhook_signature_with_wrong_secret_env_rotation(api, merchant):
    # old secret after rotation must fail
    r = post_webhook(api, payment_payload(merchant), secret="whsec_old_rotated")
    assert r.status_code == 401


def test_entry_reference_search_and_source_filter(auth_api, api, merchant):
    post_webhook(api, payment_payload(merchant))
    assert auth_api.get("/api/v1/journal-entries/?search=evt_1").json()["count"] == 1
    assert auth_api.get(
        "/api/v1/journal-entries/?source_type=WEBHOOK").json()["count"] == 1
    assert auth_api.get(
        "/api/v1/journal-entries/?source_type=MANUAL").json()["count"] == 0
