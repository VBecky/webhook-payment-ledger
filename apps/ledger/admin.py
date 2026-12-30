from django.contrib import admin

from .models import Account, JournalEntry, LedgerLine


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "type", "currency", "cached_balance", "owner", "is_active"]
    list_filter = ["type", "currency", "is_active"]
    search_fields = ["code", "name"]
    readonly_fields = ["cached_balance"]


class LedgerLineInline(admin.TabularInline):
    model = LedgerLine
    extra = 0
    readonly_fields = ["account", "direction", "amount", "currency"]
    can_delete = False


@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    list_display = ["reference", "owner", "source_type", "currency", "posted_at"]
    list_filter = ["source_type", "currency"]
    search_fields = ["reference", "description"]
    inlines = [LedgerLineInline]
    readonly_fields = ["owner", "reference", "description", "currency", "source_type",
                       "reversal_of", "webhook_event_id", "posted_at", "created_at"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
