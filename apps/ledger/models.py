from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class ImmutableLedgerError(Exception):
    """Raised when code tries to mutate or delete a posted ledger record."""


class ImmutableQuerySet(models.QuerySet):
    """Posted records: block queryset update/delete, not just instance save.

    (Raw SQL / DB superuser can still bypass anything; this closes the ORM
    path, which is what application code and admin actions use.)
    """

    def update(self, **kwargs):
        raise ImmutableLedgerError("Posted ledger records are immutable (queryset update).")

    def delete(self):
        raise ImmutableLedgerError("Posted ledger records cannot be deleted (queryset delete).")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableLedgerError("Posted ledger records are immutable (bulk_update).")


class Account(models.Model):
    class Type(models.TextChoices):
        ASSET = "ASSET", "Asset"
        LIABILITY = "LIABILITY", "Liability"
        REVENUE = "REVENUE", "Revenue"
        EXPENSE = "EXPENSE", "Expense"
        EQUITY = "EQUITY", "Equity"

    # Types whose normal balance increases with a debit.
    DEBIT_NORMAL = {Type.ASSET, Type.EXPENSE}

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="ledger_accounts")
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=160)
    type = models.CharField(max_length=16, choices=Type.choices)
    currency = models.CharField(max_length=3, default="ETB")
    cached_balance = models.DecimalField(max_digits=19, decimal_places=2, default=Decimal("0.00"))
    allow_negative = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "code"], name="uniq_account_owner_code"),
            models.CheckConstraint(
                condition=models.Q(allow_negative=True) | models.Q(cached_balance__gte=0),
                name="account_balance_non_negative_unless_allowed"),
        ]
        indexes = [models.Index(fields=["owner", "type"])]

    def __str__(self):
        return f"{self.code} ({self.currency} {self.cached_balance})"

    @property
    def is_debit_normal(self):
        return self.type in self.DEBIT_NORMAL

    def signed_delta(self, direction, amount):
        """Change to cached_balance (normal-balance terms) for one line."""
        increases = (direction == LedgerLine.Direction.DEBIT) == self.is_debit_normal
        return amount if increases else -amount


class JournalEntry(models.Model):
    class Source(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        WEBHOOK = "WEBHOOK", "Webhook"
        REVERSAL = "REVERSAL", "Reversal"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="journal_entries")
    reference = models.CharField(max_length=128)
    description = models.CharField(max_length=255, blank=True)
    currency = models.CharField(max_length=3, default="ETB")
    source_type = models.CharField(max_length=16, choices=Source.choices, default=Source.MANUAL)
    reversal_of = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal")
    webhook_event_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    # Provider order/payment reference for webhook entries; refund caps are
    # computed per (owner, external_reference, currency).
    external_reference = models.CharField(max_length=128, blank=True, db_index=True)

    class Kind(models.TextChoices):
        OTHER = "OTHER", "Other"
        PAYMENT = "PAYMENT", "Payment"
        REFUND = "REFUND", "Refund"

    entry_kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.OTHER)

    objects = ImmutableQuerySet.as_manager()
    posted_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-posted_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "reference"],
                                    name="uniq_entry_owner_reference"),
        ]
        indexes = [models.Index(fields=["owner", "source_type", "-posted_at"])]

    def __str__(self):
        return self.reference

    @property
    def is_reversed(self):
        return hasattr(self, "reversal")

    def save(self, *args, **kwargs):
        if self.pk is not None and JournalEntry.objects.filter(pk=self.pk).exists():
            raise ImmutableLedgerError(
                "Posted journal entries are immutable; post a reversal entry instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableLedgerError("Posted journal entries cannot be deleted.")


class LedgerLine(models.Model):
    class Direction(models.TextChoices):
        DEBIT = "DEBIT", "Debit"
        CREDIT = "CREDIT", "Credit"

    entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    direction = models.CharField(max_length=8, choices=Direction.choices)
    amount = models.DecimalField(max_digits=19, decimal_places=2)
    currency = models.CharField(max_length=3, default="ETB")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ImmutableQuerySet.as_manager()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0),
                                   name="ledger_line_amount_positive"),
        ]
        indexes = [models.Index(fields=["account", "-created_at"])]

    def __str__(self):
        return f"{self.direction} {self.amount} {self.currency} -> {self.account.code}"

    def save(self, *args, **kwargs):
        if self.pk is not None and LedgerLine.objects.filter(pk=self.pk).exists():
            raise ImmutableLedgerError("Posted ledger lines are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableLedgerError("Posted ledger lines cannot be deleted.")
