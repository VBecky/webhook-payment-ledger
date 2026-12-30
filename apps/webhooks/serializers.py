from rest_framework import serializers

from .models import WebhookEvent


class WebhookEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = WebhookEvent
        fields = ["id", "provider", "provider_event_id", "idempotency_key", "event_type",
                  "status", "journal_entry", "attempts", "error_message",
                  "received_at", "processed_at"]
        read_only_fields = fields
