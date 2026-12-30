import pytest
from django.utils import timezone

from apps.core.models import AuditLog
from apps.notifications.models import OutboxEvent
from apps.notifications.services import deliver_outbox, enqueue_receipt
from apps.notifications.tasks import deliver_outbox_event, publish_pending_outbox
from tests.conftest import payment_payload, post_webhook

pytestmark = pytest.mark.django_db


def make_outbox(api, merchant, email="buyer@example.com", event_id="evt_1"):
    post_webhook(api, payment_payload(merchant, event_id=event_id, customer_email=email))
    return OutboxEvent.objects.get()


def test_outbox_created_with_payment(api, merchant):
    event = make_outbox(api, merchant)
    assert event.event_type == "RECEIPT_REQUESTED"
    assert event.status == "PENDING"
    assert event.payload["customer_email"] == "buyer@example.com"


def test_outbox_dispatch_on_commit_publishes(
        api, merchant, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        post_webhook(api, payment_payload(merchant))
    event = OutboxEvent.objects.get()
    assert event.status == "PUBLISHED"  # eager Celery ran after commit
    assert event.published_at is not None
    assert event.attempts == 1


def test_delivery_is_idempotent(api, merchant):
    event = make_outbox(api, merchant)
    deliver_outbox(event.pk)
    event.refresh_from_db()
    assert event.status == "PUBLISHED" and event.attempts == 1
    deliver_outbox(event.pk)
    event.refresh_from_db()
    assert event.attempts == 1  # not re-sent


def test_failed_delivery_retries_with_backoff_then_dead_letters(api, merchant):
    event = make_outbox(api, merchant, email="buyer@fail.test")
    deliver_outbox(event.pk)
    event.refresh_from_db()
    assert event.status == "FAILED" and event.attempts == 1
    assert event.available_at > timezone.now()  # exponential backoff scheduled
    first_available = event.available_at
    deliver_outbox(event.pk, force=True)  # audit: unforced early publish is a no-op
    event.refresh_from_db()
    assert event.status == "FAILED" and event.attempts == 2
    assert event.available_at > first_available
    deliver_outbox(event.pk, force=True)
    event.refresh_from_db()
    assert event.status == "DEAD_LETTER" and event.attempts == 3
    assert "Simulated delivery failure" in event.last_error
    assert AuditLog.objects.filter(action="outbox.dead_letter").exists()
    # dead-lettered rows are not retried automatically
    deliver_outbox(event.pk)
    event.refresh_from_db()
    assert event.attempts == 3


def test_celery_task_eager_execution(api, merchant):
    event = make_outbox(api, merchant)
    result = deliver_outbox_event.apply(args=[event.pk]).get()
    assert result["status"] == "PUBLISHED"


def test_beat_sweeper_dispatches_due_rows(api, merchant):
    event = make_outbox(api, merchant)
    OutboxEvent.objects.filter(pk=event.pk).update(available_at=timezone.now())
    result = publish_pending_outbox.apply().get()
    assert result["dispatched"] == 1
    event.refresh_from_db()
    assert event.status == "PUBLISHED"


def test_beat_sweeper_skips_future_rows(api, merchant):
    event = make_outbox(api, merchant, email="buyer@fail.test")
    deliver_outbox(event.pk)  # FAILED, available_at in the future
    result = publish_pending_outbox.apply().get()
    assert result["dispatched"] == 0


def test_enqueue_receipt_dedupes_per_entry(api, merchant):
    event = make_outbox(api, merchant)
    from apps.ledger.models import JournalEntry
    entry = JournalEntry.objects.get()
    again = enqueue_receipt(owner=merchant, journal_entry=entry)
    assert again.pk == event.pk
    assert OutboxEvent.objects.count() == 1


def test_outbox_api_dead_letter_and_manual_retry(auth_api, api, merchant):
    event = make_outbox(api, merchant, email="buyer@fail.test")
    for _ in range(3):
        deliver_outbox(event.pk, force=True)
    r = auth_api.get("/api/v1/outbox-events/dead-letter/")
    assert r.json()["count"] == 1
    r = auth_api.get("/api/v1/outbox-events/?status=DEAD_LETTER")
    assert r.json()["count"] == 1
    # fix the address, manual retry resets budget and publishes
    OutboxEvent.objects.filter(pk=event.pk).update(
        payload={**event.payload, "customer_email": "buyer@example.com"})
    r = auth_api.post(f"/api/v1/outbox-events/{event.pk}/retry/")
    assert r.status_code == 200
    assert r.json()["status"] == "PUBLISHED"


def test_outbox_isolation(auth_api, api, merchant, other_user):
    make_outbox(api, merchant)
    assert auth_api.get("/api/v1/outbox-events/").json()["count"] == 1
    api.force_authenticate(other_user)
    assert api.get("/api/v1/outbox-events/").json()["count"] == 0
