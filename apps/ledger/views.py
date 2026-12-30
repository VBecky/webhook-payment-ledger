from django.core.cache import cache
from django.db import IntegrityError
from rest_framework import filters, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.core.models import log_audit

from .models import Account, JournalEntry, LedgerLine
from .serializers import (
    AccountSerializer,
    JournalEntrySerializer,
    LedgerLineSerializer,
    ManualEntrySerializer,
    ReverseEntrySerializer,
)
from .services import (
    LedgerError,
    balance_cache_version,
    bump_balance_cache,
    post_entry,
    reverse_entry,
)


class OwnerScopedViewSet(viewsets.ModelViewSet):
    """Object-level isolation: non-staff users only ever see their own rows."""

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.user.is_staff:
            return qs
        return qs.filter(owner=self.request.user)


class AccountViewSet(OwnerScopedViewSet):
    queryset = Account.objects.all()
    serializer_class = AccountSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["code", "name"]
    ordering_fields = ["code", "cached_balance", "created_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        for param in ("type", "currency", "is_active"):
            value = self.request.query_params.get(param)
            if value is not None:
                qs = qs.filter(**{param: value})
        return qs

    def perform_create(self, serializer):
        try:
            serializer.save(owner=self.request.user)
        except IntegrityError:
            raise ValidationError({"code": "You already have an account with this code."}) from None
        bump_balance_cache(self.request.user.pk)

    def perform_update(self, serializer):
        try:
            serializer.save()
        except IntegrityError:
            raise ValidationError(
                {"detail": "Update violates an account constraint."}) from None
        bump_balance_cache(serializer.instance.owner_id)

    @action(detail=False, methods=["get"], url_path="balances")
    def balances(self, request):
        """Cached balance summary; invalidated on every posting (version bump)."""
        version_owner = "global" if request.user.is_staff else request.user.pk
        cache_key = (f"ledger:balances:{request.user.pk}:"
                     f"{balance_cache_version(version_owner)}:{request.user.is_staff}")
        cached = cache.get(cache_key)
        if cached is not None:
            return Response({**cached, "cached": True})
        accounts = self.get_queryset()
        data = {"accounts": AccountSerializer(accounts, many=True).data}
        cache.set(cache_key, data, timeout=60)
        return Response({**data, "cached": False})


class JournalEntryViewSet(OwnerScopedViewSet):
    queryset = JournalEntry.objects.prefetch_related("lines__account").select_related("reversal")
    serializer_class = JournalEntrySerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["reference", "description"]
    ordering_fields = ["posted_at", "created_at"]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        source = self.request.query_params.get("source_type")
        if source:
            qs = qs.filter(source_type=source)
        return qs

    def create(self, request, *args, **kwargs):
        serializer = ManualEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            entry = post_entry(
                owner=request.user, reference=data["reference"],
                description=data.get("description", ""),
                lines=[(line["account"], line["direction"], line["amount"])
                       for line in data["lines"]])
        except LedgerError as exc:
            raise ValidationError({"detail": str(exc)}) from None
        except IntegrityError:
            raise ValidationError(
                {"reference": "An entry with this reference already exists."}) from None
        log_audit("ledger.entry_posted", "journal_entry", entry.pk, actor=request.user,
                  metadata={"reference": entry.reference},
                  request_id=getattr(request, "request_id", ""))
        entry = self.get_queryset().get(pk=entry.pk)
        return Response(JournalEntrySerializer(entry).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        entry = self.get_object()
        serializer = ReverseEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            reversal = reverse_entry(
                entry=entry, reference=serializer.validated_data["reference"],
                description=serializer.validated_data.get("description", ""))
        except LedgerError as exc:
            raise ValidationError({"detail": str(exc)}) from None
        except IntegrityError:
            raise ValidationError(
                {"reference": "An entry with this reference already exists."}) from None
        log_audit("ledger.entry_reversed", "journal_entry", entry.pk, actor=request.user,
                  metadata={"reversal_id": reversal.pk},
                  request_id=getattr(request, "request_id", ""))
        reversal = self.get_queryset().get(pk=reversal.pk)
        return Response(JournalEntrySerializer(reversal).data, status=status.HTTP_201_CREATED)


class LedgerLineViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = LedgerLine.objects.none()
    serializer_class = LedgerLineSerializer
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ["created_at", "amount"]

    def get_queryset(self):
        qs = LedgerLine.objects.select_related("account", "entry")
        if not self.request.user.is_staff:
            qs = qs.filter(entry__owner=self.request.user)
        account = self.request.query_params.get("account")
        if account:
            qs = qs.filter(account_id=account)
        direction = self.request.query_params.get("direction")
        if direction:
            qs = qs.filter(direction=direction)
        return qs


class IsOwnerOrStaff(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        return request.user.is_staff or getattr(obj, "owner_id", None) == request.user.pk
