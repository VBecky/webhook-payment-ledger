from django.contrib import admin

from .models import OutboxEvent


@admin.register(OutboxEvent)
class OutboxEventAdmin(admin.ModelAdmin):
    list_display = ["event_type", "aggregate_id", "status", "attempts", "owner", "created_at"]
    list_filter = ["status", "event_type"]
    readonly_fields = [f.name for f in OutboxEvent._meta.fields]
