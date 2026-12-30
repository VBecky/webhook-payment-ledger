from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.ledger.models import Account, ImmutableLedgerError, JournalEntry, LedgerLine
from apps.ledger.services import (
    LedgerError,
    derived_balance,
    get_or_create_system_accounts,
    post_entry,
    reverse_entry,
    to_money,
)

pytestmark = pytest.mark.django_db
D, C = LedgerLine.Direction.DEBIT, LedgerLine.Direction.CREDIT


@pytest.fixture
def accounts(merchant):
    return get_or_create_system_accounts(merchant)


def test_balanced_posting_updates_cached_balances(merchant, accounts):
    clearing, revenue = accounts
    entry = post_entry(owner=merchant, reference="e1",
                       lines=[(clearing, D, "100.00"), (revenue, C, "100.00")])
    clearing.refresh_from_db()
    revenue.refresh_from_db()
    assert clearing.cached_balance == Decimal("100.00")
    assert revenue.cached_balance == Decimal("100.00")
    assert derived_balance(clearing) == clearing.cached_balance
    assert derived_balance(revenue) == revenue.cached_balance
    assert entry.lines.count() == 2


def test_unbalanced_entry_rejected_and_nothing_written(merchant, accounts):
    clearing, revenue = accounts
    with pytest.raises(LedgerError, match="Unbalanced"):
        post_entry(owner=merchant, reference="bad",
                   lines=[(clearing, D, "100.00"), (revenue, C, "99.00")])
    assert JournalEntry.objects.count() == 0
    clearing.refresh_from_db()
    assert clearing.cached_balance == Decimal("0.00")


def test_single_line_and_zero_and_negative_amounts_rejected(merchant, accounts):
    clearing, revenue = accounts
    with pytest.raises(LedgerError):
        post_entry(owner=merchant, reference="one", lines=[(clearing, D, "1.00")])
    with pytest.raises(LedgerError):
        post_entry(owner=merchant, reference="zero",
                   lines=[(clearing, D, "0.00"), (revenue, C, "0.00")])
    with pytest.raises(LedgerError):
        post_entry(owner=merchant, reference="neg",
                   lines=[(clearing, D, "-5.00"), (revenue, C, "-5.00")])


def test_float_money_rejected_decimal_precision_kept():
    with pytest.raises(LedgerError, match="float"):
        to_money(10.5)
    assert to_money("0.10") + to_money("0.20") == Decimal("0.30")
    # Audit round: >2dp is rejected, never silently rounded.
    with pytest.raises(LedgerError):
        to_money("19.999")


def test_insufficient_balance_blocked(merchant, accounts):
    clearing, revenue = accounts
    with pytest.raises(LedgerError, match="Insufficient"):
        post_entry(owner=merchant, reference="refund-first",
                   lines=[(revenue, D, "50.00"), (clearing, C, "50.00")])


def test_allow_negative_account_can_go_below_zero(merchant):
    overdraft = Account.objects.create(
        owner=merchant, code="OVERDRAFT", name="Overdraft", type="ASSET",
        allow_negative=True)
    revenue = Account.objects.create(
        owner=merchant, code="REV", name="Revenue", type="REVENUE")
    # credit the overdraft asset below zero against an equity debit
    equity = Account.objects.create(
        owner=merchant, code="EQ", name="Equity", type="EQUITY", allow_negative=True)
    post_entry(owner=merchant, reference="od2",
               lines=[(equity, D, "30.00"), (overdraft, C, "30.00")])
    overdraft.refresh_from_db()
    assert overdraft.cached_balance == Decimal("-30.00")
    assert revenue.cached_balance == Decimal("0.00")


def test_db_check_constraint_blocks_negative_cached_balance(merchant):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Account.objects.create(owner=merchant, code="NEG", name="Neg", type="ASSET",
                                   cached_balance=Decimal("-1.00"))


def test_db_check_constraint_blocks_nonpositive_line(merchant, accounts):
    clearing, revenue = accounts
    entry = post_entry(owner=merchant, reference="e1",
                       lines=[(clearing, D, "1.00"), (revenue, C, "1.00")])
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            LedgerLine.objects.create(entry=entry, account=clearing, direction=D,
                                      amount=Decimal("0.00"))


def test_cross_owner_accounts_rejected(merchant, other_user, accounts):
    clearing, _ = accounts
    foreign = Account.objects.create(owner=other_user, code="F", name="F", type="REVENUE")
    with pytest.raises(LedgerError, match="belong"):
        post_entry(owner=merchant, reference="x",
                   lines=[(clearing, D, "1.00"), (foreign, C, "1.00")])


def test_currency_mismatch_rejected(merchant, accounts):
    clearing, _ = accounts
    usd_revenue = Account.objects.create(owner=merchant, code="REV_USD", name="R",
                                         type="REVENUE", currency="USD")
    with pytest.raises(LedgerError, match="currency"):
        post_entry(owner=merchant, reference="fx",
                   lines=[(clearing, D, "1.00"), (usd_revenue, C, "1.00")])


def test_duplicate_reference_unique_constraint(merchant, accounts):
    clearing, revenue = accounts
    post_entry(owner=merchant, reference="dup",
               lines=[(clearing, D, "1.00"), (revenue, C, "1.00")])
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            post_entry(owner=merchant, reference="dup",
                       lines=[(clearing, D, "1.00"), (revenue, C, "1.00")])


def test_posted_entry_and_lines_immutable(merchant, accounts):
    clearing, revenue = accounts
    entry = post_entry(owner=merchant, reference="im",
                       lines=[(clearing, D, "1.00"), (revenue, C, "1.00")])
    entry.description = "tamper"
    with pytest.raises(ImmutableLedgerError):
        entry.save()
    with pytest.raises(ImmutableLedgerError):
        entry.delete()
    line = entry.lines.first()
    line.amount = Decimal("999.00")
    with pytest.raises(ImmutableLedgerError):
        line.save()
    with pytest.raises(ImmutableLedgerError):
        line.delete()


def test_reversal_restores_balances_and_original_untouched(merchant, accounts):
    clearing, revenue = accounts
    entry = post_entry(owner=merchant, reference="orig",
                       lines=[(clearing, D, "80.00"), (revenue, C, "80.00")])
    reversal = reverse_entry(entry=entry, reference="orig-reversal")
    clearing.refresh_from_db()
    revenue.refresh_from_db()
    assert clearing.cached_balance == Decimal("0.00")
    assert revenue.cached_balance == Decimal("0.00")
    assert reversal.reversal_of_id == entry.pk
    assert reversal.source_type == JournalEntry.Source.REVERSAL
    entry.refresh_from_db()
    assert entry.is_reversed is True


def test_double_reversal_and_reversing_reversal_rejected(merchant, accounts):
    clearing, revenue = accounts
    entry = post_entry(owner=merchant, reference="orig",
                       lines=[(clearing, D, "10.00"), (revenue, C, "10.00")])
    reversal = reverse_entry(entry=entry, reference="rev1")
    with pytest.raises(LedgerError, match="already been reversed"):
        reverse_entry(entry=entry, reference="rev2")
    with pytest.raises(LedgerError, match="cannot itself"):
        reverse_entry(entry=reversal, reference="rev3")


def test_multi_line_entry(merchant):
    cash = Account.objects.create(owner=merchant, code="CASH", name="Cash", type="ASSET")
    fees = Account.objects.create(owner=merchant, code="FEES", name="Fees", type="EXPENSE")
    revenue = Account.objects.create(owner=merchant, code="REV", name="Rev", type="REVENUE")
    post_entry(owner=merchant, reference="split",
               lines=[(cash, D, "97.00"), (fees, D, "3.00"), (revenue, C, "100.00")])
    for account, expected in [(cash, "97.00"), (fees, "3.00"), (revenue, "100.00")]:
        account.refresh_from_db()
        assert account.cached_balance == Decimal(expected)
        assert derived_balance(account) == account.cached_balance


def test_manual_entry_api_and_reverse_api(auth_api, merchant, accounts):
    clearing, revenue = accounts
    r = auth_api.post("/api/v1/journal-entries/", {
        "reference": "manual-1", "description": "Sale",
        "lines": [{"account": clearing.pk, "direction": "DEBIT", "amount": "40.00"},
                  {"account": revenue.pk, "direction": "CREDIT", "amount": "40.00"}]},
        format="json")
    assert r.status_code == 201, r.content
    entry_id = r.json()["id"]
    assert len(r.json()["lines"]) == 2
    r = auth_api.post(f"/api/v1/journal-entries/{entry_id}/reverse/",
                      {"reference": "manual-1-reversal"}, format="json")
    assert r.status_code == 201
    revenue.refresh_from_db()
    assert revenue.cached_balance == Decimal("0.00")
    # entries cannot be edited or deleted through the API
    assert auth_api.patch(f"/api/v1/journal-entries/{entry_id}/", {},
                          format="json").status_code == 405
    assert auth_api.delete(f"/api/v1/journal-entries/{entry_id}/").status_code == 405


def test_manual_entry_api_unbalanced_400(auth_api, accounts):
    clearing, revenue = accounts
    r = auth_api.post("/api/v1/journal-entries/", {
        "reference": "bad-1",
        "lines": [{"account": clearing.pk, "direction": "DEBIT", "amount": "40.00"},
                  {"account": revenue.pk, "direction": "CREDIT", "amount": "41.00"}]},
        format="json")
    assert r.status_code == 400


def test_ledger_lines_api_isolation(auth_api, api, merchant, other_user, accounts):
    clearing, revenue = accounts
    post_entry(owner=merchant, reference="e1",
               lines=[(clearing, D, "5.00"), (revenue, C, "5.00")])
    assert auth_api.get("/api/v1/ledger-lines/").json()["count"] == 2
    r = auth_api.get(f"/api/v1/ledger-lines/?account={clearing.pk}&direction=DEBIT")
    assert r.json()["count"] == 1
    api.force_authenticate(other_user)
    assert api.get("/api/v1/ledger-lines/").json()["count"] == 0
    assert api.get("/api/v1/journal-entries/").json()["count"] == 0
