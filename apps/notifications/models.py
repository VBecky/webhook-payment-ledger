from django.conf import settings
from django.db import models
from django.utils import timezone


class OutboxEvent(models.Model):
    """Transactional outbox row.

    Written in the same DB transaction as the ledger posting, dispatched to
    Celery via transaction.on_commit, and swept by a beat task if dispatch
    was lost. Delivery is idempotent: a PUBLISHED row is never re-sent.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PUBLISHED = "PUBLISHED", "Published"
        FAILED = "FAILED", "Failed (retry scheduled)"
        DEAD_LETTER = "DEAD_LETTER", "Dead letter"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="outbox_events")
    event_type = models.CharField(max_length=64, default="RECEIPT_REQUESTED")
    aggregate_type = models.CharField(max_length=64, default="journal_entry")
    aggregate_id = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING,
                              db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=3)
    last_error = models.TextField(blank=True)
    available_at = models.DateTimeField(default=timezone.now, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["event_type", "aggregate_type", "aggregate_id"],
                name="uniq_outbox_event_aggregate"),
        ]
        indexes = [models.Index(fields=["status", "available_at"])]

    def __str__(self):
        return f"{self.event_type} {self.aggregate_type}:{self.aggregate_id} [{self.status}]"
