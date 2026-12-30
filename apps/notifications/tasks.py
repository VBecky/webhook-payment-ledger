from celery import shared_task
from django.utils import timezone

from .models import OutboxEvent
from .services import deliver_outbox


@shared_task(bind=True, max_retries=3, retry_backoff=True, retry_jitter=True,
             acks_late=True, name="apps.notifications.tasks.deliver_outbox_event")
def deliver_outbox_event(self, event_id):
    """Celery wrapper. Business retry/DLQ state lives on the outbox row so it
    survives worker restarts; Celery retries cover broker/worker failures."""
    event = deliver_outbox(event_id)
    return {"outbox_id": event.pk, "status": event.status, "attempts": event.attempts}


@shared_task(name="apps.notifications.tasks.publish_pending_outbox")
def publish_pending_outbox(limit=100):
    """Beat sweeper: dispatch due PENDING/FAILED rows whose on_commit dispatch
    was lost (e.g. process died between commit and broker publish)."""
    due = list(OutboxEvent.objects.filter(
        status__in=[OutboxEvent.Status.PENDING, OutboxEvent.Status.FAILED],
        available_at__lte=timezone.now(),
    ).order_by("available_at")[:limit])
    for event in due:
        deliver_outbox_event.delay(event.pk)
    return {"dispatched": len(due)}
