from django.contrib import admin

from .models import WebhookEvent


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ["provider_event_id", "event_type", "status", "owner", "attempts",
                    "received_at"]
    list_filter = ["status", "event_type", "provider"]
    search_fields = ["provider_event_id", "idempotency_key"]
    readonly_fields = [f.name for f in WebhookEvent._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
