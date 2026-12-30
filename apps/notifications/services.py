import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.models import log_audit

from .models import OutboxEvent

logger = logging.getLogger(__name__)


class TransientDeliveryError(Exception):
    """Retryable delivery failure (simulated provider / SMTP style)."""


def enqueue_receipt(*, owner, journal_entry, customer_email="", amount="", currency=""):
    """Create (or fetch) the outbox row and dispatch after commit."""
    event, _ = OutboxEvent.objects.get_or_create(
        event_type="RECEIPT_REQUESTED",
        aggregate_type="journal_entry",
        aggregate_id=str(journal_entry.pk),
        defaults={
            "owner": owner,
            "max_attempts": settings.OUTBOX_MAX_ATTEMPTS,
            "payload": {
                "journal_entry_id": journal_entry.pk,
                "reference": journal_entry.reference,
                "customer_email": customer_email,
                "amount": str(amount),
                "currency": currency or journal_entry.currency,
            },
        },
    )

    def _dispatch():
        from .tasks import deliver_outbox_event
        deliver_outbox_event.delay(event.pk)

    transaction.on_commit(_dispatch)
    return event


def _send_receipt(payload):
    """Simulated receipt sender. No network calls.

    Addresses at fail.test always fail transiently so retry/DLQ behaviour is
    demonstrable and testable; anything else succeeds.
    """
    email = (payload or {}).get("customer_email", "")
    if email.endswith("@fail.test"):
        raise TransientDeliveryError(f"Simulated delivery failure for {email}")
    logger.info("Receipt sent for entry %s to %s",
                payload.get("journal_entry_id"), email or "(no email)")
    return True


def deliver_outbox(event_id, force=False):
    """Attempt delivery once. Idempotent; schedules backoff or dead-letters.

    A duplicate publish arriving before available_at must not burn an
    attempt (that would dead-letter early); only an operator retry forces.
    """
    with transaction.atomic():
        event = OutboxEvent.objects.select_for_update().get(pk=event_id)
        if event.status == OutboxEvent.Status.PUBLISHED:
            return event  # idempotent: already delivered
        if event.status == OutboxEvent.Status.DEAD_LETTER:
            return event
        if not force and event.available_at > timezone.now():
            return event  # backoff not elapsed yet
        event.attempts += 1
        try:
            _send_receipt(event.payload)
        except TransientDeliveryError as exc:
            event.last_error = str(exc)
            if event.attempts >= event.max_attempts:
                event.status = OutboxEvent.Status.DEAD_LETTER
                log_audit("outbox.dead_letter", "outbox_event", event.pk,
                          actor=event.owner, metadata={"error": str(exc),
                                                       "attempts": event.attempts})
            else:
                event.status = OutboxEvent.Status.FAILED
                backoff = settings.OUTBOX_BACKOFF_BASE_SECONDS * (2 ** (event.attempts - 1))
                event.available_at = timezone.now() + timedelta(seconds=backoff)
            event.save(update_fields=["attempts", "last_error", "status",
                                      "available_at", "updated_at"])
            return event
        event.status = OutboxEvent.Status.PUBLISHED
        event.published_at = timezone.now()
        event.last_error = ""
        event.save(update_fields=["attempts", "status", "published_at",
                                  "last_error", "updated_at"])
        return event
