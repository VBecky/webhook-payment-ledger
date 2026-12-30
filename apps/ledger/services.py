"""Ledger posting service.

All money movement goes through here so the invariants live in one place:
balanced entries, Decimal-only amounts, deterministic row locking, cached
balances updated in the same transaction as the lines that justify them.
"""
import re
import uuid
from decimal import Decimal

from django.core.cache import cache
from django.db import transaction

from .models import Account, JournalEntry, LedgerLine

CENT = Decimal("0.01")
# Canonical money only: optional minus, up to 17 integer digits (Decimal(19,2)),
# at most 2 decimal places. Silent rounding of "10.005" -> 10.01, scientific
# notation, underscores, NaN/Infinity and floats are all rejected: money
# parsing must never guess.
_MONEY_RE = re.compile(r"^-?\d{1,17}(\.\d{1,2})?$")
MAX_MONEY = Decimal("99999999999999999.99")


class LedgerError(ValueError):
    """Business-rule violation; safe to show to API clients."""


def to_money(value):
    if isinstance(value, bool) or isinstance(value, float):
        raise LedgerError("Money amounts must not be floats; send a string like \"10.50\".")
    if isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, Decimal):
        amount = value
    elif isinstance(value, str) and _MONEY_RE.match(value):
        amount = Decimal(value)
    else:
        raise LedgerError(f"Invalid money amount: {value!r}")
    if not amount.is_finite() or amount != amount.quantize(CENT) or abs(amount) > MAX_MONEY:
        raise LedgerError(f"Invalid money amount: {value!r}")
    return amount.quantize(CENT)


def _bump_token(key):
    # Random token, not a counter: if the version key is evicted, a counter
    # restarting at 0 could resurrect stale data cached under the old "0".
    cache.set(key, uuid.uuid4().hex, timeout=None)


def bump_balance_cache(owner_id):
    _bump_token(f"ledger:accounts:version:{owner_id}")
    _bump_token("ledger:accounts:version:global")  # staff view spans owners


def balance_cache_version(owner_id):
    key = f"ledger:accounts:version:{owner_id}"
    token = cache.get(key)
    if token is None:
        token = uuid.uuid4().hex
        cache.set(key, token, timeout=None)
    return token


@transaction.atomic
def post_entry(*, owner, reference, lines, description="", source_type=JournalEntry.Source.MANUAL,
               reversal_of=None, webhook_event_id=None, external_reference="",
               entry_kind=JournalEntry.Kind.OTHER):
    """Post a balanced journal entry.

    lines: iterable of (account_or_id, direction, amount).
    Accounts are locked with select_for_update in ascending id order so two
    concurrent postings touching the same accounts cannot deadlock.
    """
    if source_type != JournalEntry.Source.WEBHOOK and str(reference).startswith("wh:"):
        # Reserved namespace: a manual entry must not squat the reference a
        # future webhook posting will need (that would block real money).
        raise LedgerError("References starting with 'wh:' are reserved for webhooks.")
    prepared = []
    for account, direction, amount in lines:
        account_id = account.pk if isinstance(account, Account) else int(account)
        if direction not in LedgerLine.Direction.values:
            raise LedgerError(f"Unknown direction: {direction}")
        prepared.append((account_id, direction, to_money(amount)))
    if len(prepared) < 2:
        raise LedgerError("A journal entry needs at least two lines.")

    debits = sum(a for _, d, a in prepared if d == LedgerLine.Direction.DEBIT)
    credits = sum(a for _, d, a in prepared if d == LedgerLine.Direction.CREDIT)
    if debits != credits:
        raise LedgerError(f"Unbalanced entry: debits {debits} != credits {credits}.")
    if any(amount <= 0 for _, _, amount in prepared):
        raise LedgerError("Line amounts must be positive.")

    account_ids = sorted({account_id for account_id, _, _ in prepared})
    locked = {
        account.pk: account
        for account in Account.objects.select_for_update().filter(pk__in=account_ids).order_by("pk")
    }
    if len(locked) != len(account_ids):
        raise LedgerError("One or more accounts do not exist.")

    currencies = set()
    deltas = {}
    for account_id, direction, amount in prepared:
        account = locked[account_id]
        if account.owner_id != owner.pk:
            raise LedgerError("All accounts in an entry must belong to the entry owner.")
        if not account.is_active:
            raise LedgerError(f"Account {account.code} is inactive.")
        currencies.add(account.currency)
        deltas[account_id] = deltas.get(account_id, Decimal("0.00")) + account.signed_delta(
            direction, amount)
    if len(currencies) != 1:
        raise LedgerError("All lines in an entry must share one currency.")
    currency = currencies.pop()

    for account_id, delta in deltas.items():
        account = locked[account_id]
        new_balance = account.cached_balance + delta
        if new_balance < 0 and not account.allow_negative:
            raise LedgerError(
                f"Insufficient balance in {account.code}: {account.cached_balance} {currency} "
                f"cannot cover this posting.")
        account.cached_balance = new_balance

    entry = JournalEntry.objects.create(
        owner=owner, reference=reference, description=description, currency=currency,
        source_type=source_type, reversal_of=reversal_of, webhook_event_id=webhook_event_id,
        external_reference=external_reference, entry_kind=entry_kind)
    LedgerLine.objects.bulk_create([
        LedgerLine(entry=entry, account_id=account_id, direction=direction,
                   amount=amount, currency=currency)
        for account_id, direction, amount in prepared
    ])
    for account in locked.values():
        if account.pk in deltas:
            account.save(update_fields=["cached_balance", "updated_at"])
    transaction.on_commit(lambda: bump_balance_cache(owner.pk))
    return entry


@transaction.atomic
def reverse_entry(*, entry, reference, description=""):
    """Correct a posted entry by posting its mirror image. Original stays untouched."""
    original = (
        JournalEntry.objects.select_for_update().prefetch_related("lines").get(pk=entry.pk)
    )
    if hasattr(original, "reversal"):
        raise LedgerError("This entry has already been reversed.")
    if original.source_type == JournalEntry.Source.REVERSAL:
        raise LedgerError("A reversal entry cannot itself be reversed; post a new entry.")
    lines = [
        (line.account_id,
         LedgerLine.Direction.CREDIT if line.direction == LedgerLine.Direction.DEBIT
         else LedgerLine.Direction.DEBIT,
         line.amount)
        for line in original.lines.all()
    ]
    return post_entry(
        owner=original.owner, reference=reference, lines=lines,
        description=description or f"Reversal of {original.reference}",
        source_type=JournalEntry.Source.REVERSAL, reversal_of=original)


def derived_balance(account):
    """Recompute a balance from lines; used to prove the cache never drifts."""
    total = Decimal("0.00")
    for line in account.lines.all():
        total += account.signed_delta(line.direction, line.amount)
    return total


def get_or_create_system_accounts(owner, currency="ETB"):
    clearing, _ = Account.objects.get_or_create(
        owner=owner, code=f"PAYMENT_CLEARING_{currency}",
        defaults={"name": "Payment clearing", "type": Account.Type.ASSET,
                  "currency": currency, "allow_negative": False})
    revenue, _ = Account.objects.get_or_create(
        owner=owner, code=f"MERCHANT_REVENUE_{currency}",
        defaults={"name": "Merchant revenue", "type": Account.Type.REVENUE,
                  "currency": currency, "allow_negative": False})
    return clearing, revenue
