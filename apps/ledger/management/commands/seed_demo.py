"""Seed a demo merchant with system accounts and one balanced entry.

Idempotent: safe to run repeatedly. Demo credentials are printed, never
hardcoded into settings; override with --username/--password.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.ledger.models import JournalEntry, LedgerLine
from apps.ledger.services import get_or_create_system_accounts, post_entry

User = get_user_model()


class Command(BaseCommand):
    help = "Create a demo merchant, system accounts, and one sample payment entry."

    def add_arguments(self, parser):
        parser.add_argument("--username", default="demo_merchant")
        parser.add_argument("--email", default="demo@example.com")
        parser.add_argument("--password", default="demo-password-change-me")

    def handle(self, *args, **options):
        user, created = User.objects.get_or_create(
            username=options["username"], defaults={"email": options["email"]})
        if created:
            user.set_password(options["password"])
            user.save()
        clearing, revenue = get_or_create_system_accounts(user, "ETB")
        if not JournalEntry.objects.filter(owner=user, reference="seed:demo-payment").exists():
            post_entry(owner=user, reference="seed:demo-payment",
                       description="Seed demo payment",
                       lines=[(clearing, LedgerLine.Direction.DEBIT, "250.00"),
                              (revenue, LedgerLine.Direction.CREDIT, "250.00")])
        clearing.refresh_from_db()
        revenue.refresh_from_db()
        self.stdout.write(self.style.SUCCESS(
            f"Demo merchant '{user.username}' (id={user.pk}) ready. "
            f"Clearing={clearing.cached_balance} ETB, Revenue={revenue.cached_balance} ETB. "
            f"Use merchant_id={user.pk} in webhook payloads."))
