from rest_framework import serializers

from .models import OutboxEvent


class OutboxEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutboxEvent
        fields = ["id", "event_type", "aggregate_type", "aggregate_id", "payload",
                  "status", "attempts", "max_attempts", "last_error",
                  "available_at", "published_at", "created_at"]
        read_only_fields = fields
