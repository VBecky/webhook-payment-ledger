from django.conf import settings
from django.db import models


class WebhookEvent(models.Model):
    """One received provider webhook, kept for audit and safe reprocessing.

    Dedup is enforced by the database, not by hope: (provider,
    provider_event_id) and (provider, idempotency_key) are unique, so a
    concurrent duplicate loses the insert race and is answered from the
    winner's row instead of posting to the ledger twice.
    """

    class Status(models.TextChoices):
        RECEIVED = "RECEIVED", "Received"
        PROCESSING = "PROCESSING", "Processing"
        PROCESSED = "PROCESSED", "Processed"
        FAILED = "FAILED", "Failed"
        DUPLICATE = "DUPLICATE", "Duplicate"
        IGNORED = "IGNORED", "Ignored"

    class EventType(models.TextChoices):
        PAYMENT_SUCCEEDED = "payment.succeeded", "Payment succeeded"
        PAYMENT_FAILED = "payment.failed", "Payment failed"
        REFUND_SUCCEEDED = "refund.succeeded", "Refund succeeded"

    provider = models.CharField(max_length=64, default="simulatedpay")
    provider_event_id = models.CharField(max_length=128)
    idempotency_key = models.CharField(max_length=128, null=True, blank=True)
    event_type = models.CharField(max_length=64, db_index=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.PROTECT, related_name="webhook_events")
    payload = models.JSONField(default=dict)
    payload_hash = models.CharField(max_length=64)
    raw_body = models.TextField()
    headers = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices,
                              default=Status.RECEIVED, db_index=True)
    journal_entry = models.ForeignKey(
        "ledger.JournalEntry", null=True, blank=True,
        on_delete=models.PROTECT, related_name="webhook_events")
    attempts = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-received_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "provider_event_id"],
                                    name="uniq_webhook_provider_event"),
            models.UniqueConstraint(
                fields=["provider", "idempotency_key"],
                condition=models.Q(idempotency_key__isnull=False),
                name="uniq_webhook_provider_idempotency_key"),
        ]
        indexes = [models.Index(fields=["status", "-received_at"])]

    def __str__(self):
        return f"{self.provider}:{self.provider_event_id} [{self.status}]"
