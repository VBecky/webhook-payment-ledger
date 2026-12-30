"""Webhook processing: verified payload -> balanced ledger posting + outbox.

State machine: RECEIVED -> PROCESSING -> PROCESSED | FAILED | IGNORED.
A FAILED event can be reprocessed by its owner/staff after the cause is
fixed; a PROCESSED event is never processed again.
"""
import logging
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.models import log_audit
from apps.ledger.models import JournalEntry, LedgerLine
from apps.ledger.services import LedgerError, get_or_create_system_accounts, post_entry, to_money
from apps.notifications.services import enqueue_receipt

from .models import WebhookEvent

logger = logging.getLogger(__name__)
User = get_user_model()

KNOWN_TYPES = set(WebhookEvent.EventType.values)


class WebhookProcessingError(ValueError):
    pass


def _data(payload):
    data = payload.get("data")
    if not isinstance(data, dict):
        raise WebhookProcessingError("payload.data must be an object.")
    return data


def _merchant(payload):
    merchant_id = _data(payload).get("merchant_id")
    if merchant_id is None:
        raise WebhookProcessingError("payload.data.merchant_id is required.")
    if isinstance(merchant_id, bool) or not isinstance(merchant_id, (int, str)) \
            or not str(merchant_id).isdigit():
        raise WebhookProcessingError("payload.data.merchant_id must be an integer id.")
    # Row lock serialises money movement per merchant on PostgreSQL, so two
    # concurrent refunds cannot both pass the cumulative refund cap.
    merchant = (User.objects.select_for_update()
                .filter(pk=int(merchant_id), is_active=True).first())
    if merchant is None:
        raise WebhookProcessingError("Unknown or inactive merchant.")
    return merchant


def process_event(event: WebhookEvent, request_id="") -> WebhookEvent:
    """Process one stored event exactly once. Safe to call on duplicates."""
    with transaction.atomic():
        event = WebhookEvent.objects.select_for_update().get(pk=event.pk)
        if event.status == WebhookEvent.Status.PROCESSED:
            return event
        event.status = WebhookEvent.Status.PROCESSING
        event.attempts += 1
        # Assign owner BEFORE the savepoint below: a FAILED event must stay
        # visible to its merchant for reprocessing, even though _apply's
        # writes roll back.
        data = (event.payload or {}).get("data")
        merchant_id = data.get("merchant_id") if isinstance(data, dict) else None
        if event.owner_id is None and isinstance(merchant_id, int) \
                and not isinstance(merchant_id, bool):
            owner = User.objects.filter(pk=merchant_id).first()
            if owner is not None:
                event.owner = owner
        event.save(update_fields=["status", "attempts", "owner"])
        try:
            with transaction.atomic():  # savepoint: a DB conflict must not
                entry = _apply(event)   # poison the outer transaction
        except (WebhookProcessingError, LedgerError, IntegrityError) as exc:
            event.status = WebhookEvent.Status.FAILED
            event.error_message = ("Conflicting ledger state; safe to retry."
                                   if isinstance(exc, IntegrityError) else str(exc))
            event.save(update_fields=["status", "error_message"])
            log_audit("webhook.failed", "webhook_event", event.pk, actor=event.owner,
                      metadata={"error": str(exc)}, request_id=request_id)
            return event
        event.journal_entry = entry
        event.status = (WebhookEvent.Status.PROCESSED if entry is not None
                        else WebhookEvent.Status.IGNORED)
        event.error_message = ""
        event.processed_at = timezone.now()
        event.save(update_fields=["journal_entry", "status", "error_message", "processed_at"])
        log_audit("webhook.processed", "webhook_event", event.pk, actor=event.owner,
                  metadata={"event_type": event.event_type,
                            "journal_entry_id": entry.pk if entry else None},
                  request_id=request_id)
        return event


def _entry_total(owner, reference, currency, kind):
    """Sum of posted entry amounts for one external reference/kind.

    Reversed entries are excluded: a reversed payment cannot be refunded,
    and a reversed refund frees cap again.
    """
    total = (LedgerLine.objects.filter(
        entry__owner=owner, entry__external_reference=reference,
        entry__currency=currency, entry__entry_kind=kind,
        entry__reversal__isnull=True, direction=LedgerLine.Direction.DEBIT)
        .aggregate(s=Sum("amount"))["s"])
    return total or Decimal("0.00")


def _apply(event):
    if event.event_type not in KNOWN_TYPES:
        raise WebhookProcessingError(f"Unsupported event type: {event.event_type}")
    payload = event.payload or {}
    data = _data(payload)
    merchant = _merchant(payload)
    if event.owner_id != merchant.pk:
        event.owner = merchant
        event.save(update_fields=["owner"])

    if event.event_type == WebhookEvent.EventType.PAYMENT_FAILED:
        return None  # recorded, no money moved

    amount = to_money(data.get("amount"))
    if amount <= 0:
        raise WebhookProcessingError("amount must be positive.")
    raw_currency = data.get("currency") or "ETB"
    if not isinstance(raw_currency, str):
        raise WebhookProcessingError("currency must be a 3-letter code.")
    currency = raw_currency.strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        raise WebhookProcessingError("currency must be a 3-letter code.")
    raw_reference = data.get("reference")
    if raw_reference is not None and not isinstance(raw_reference, str):
        raise WebhookProcessingError("reference must be a string.")
    reference = (raw_reference or event.provider_event_id)[:128]
    raw_email = data.get("customer_email") or ""
    if not isinstance(raw_email, str) or len(raw_email) > 254:
        raise WebhookProcessingError("customer_email must be a string.")
    clearing, revenue = get_or_create_system_accounts(merchant, currency)

    if event.event_type == WebhookEvent.EventType.PAYMENT_SUCCEEDED:
        lines = [(clearing, LedgerLine.Direction.DEBIT, amount),
                 (revenue, LedgerLine.Direction.CREDIT, amount)]
        description = f"Payment {reference}"[:255]
        kind = JournalEntry.Kind.PAYMENT
    else:
        # Refund integrity: tied to the original payment reference, same
        # currency, cumulative refunds never exceed cumulative payments.
        # (Balance alone is not enough: other orders' money must not fund
        # a second refund of this order.)
        paid = _entry_total(merchant, reference, currency, JournalEntry.Kind.PAYMENT)
        if paid <= 0:
            raise WebhookProcessingError(
                "Refund has no matching payment for this reference/currency.")
        refunded = _entry_total(merchant, reference, currency, JournalEntry.Kind.REFUND)
        if refunded + amount > paid:
            raise WebhookProcessingError(
                f"Refund exceeds original payment: paid {paid}, "
                f"already refunded {refunded}, requested {amount}.")
        lines = [(revenue, LedgerLine.Direction.DEBIT, amount),
                 (clearing, LedgerLine.Direction.CREDIT, amount)]
        description = f"Refund {reference}"[:255]
        kind = JournalEntry.Kind.REFUND

    entry = post_entry(
        owner=merchant, reference=f"wh:{event.provider}:{event.provider_event_id}",
        lines=lines, description=description,
        source_type=JournalEntry.Source.WEBHOOK, webhook_event_id=event.pk,
        external_reference=reference, entry_kind=kind)
    enqueue_receipt(owner=merchant, journal_entry=entry,
                    customer_email=raw_email, amount=amount, currency=currency)
    return entry
