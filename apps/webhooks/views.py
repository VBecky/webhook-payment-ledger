import hashlib
import json
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import filters, permissions, status, throttling, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import BaseParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import WebhookEvent
from .security import SignatureError, verify_signature
from .serializers import WebhookEventSerializer
from .services import process_event

logger = logging.getLogger(__name__)


class RawBodyParser(BaseParser):
    """Keep the exact bytes: signature verification must not re-serialise JSON."""
    media_type = "*/*"

    def parse(self, stream, media_type=None, parser_context=None):
        return stream.read()


class WebhookThrottle(throttling.AnonRateThrottle):
    scope = "webhook"


def _error(code, message, http_status, request):
    return Response({"error": {"code": code, "message": message, "details": {},
                               "request_id": getattr(request, "request_id", None)}},
                    status=http_status)


def _event_response(event, duplicate, http_status=status.HTTP_200_OK):
    return Response({
        "id": event.pk,
        "provider_event_id": event.provider_event_id,
        "event_type": event.event_type,
        "status": event.status,
        "duplicate": duplicate,
        "journal_entry_id": event.journal_entry_id,
        "error_message": event.error_message,
    }, status=http_status)


class PaymentWebhookView(APIView):
    """POST /api/v1/webhooks/payments/ — public, HMAC-authenticated.

    Order matters: size cap -> signature -> JSON shape -> dedup insert
    (unique constraints arbitrate races) -> process exactly once.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    parser_classes = [RawBodyParser]
    throttle_classes = [WebhookThrottle]

    @extend_schema(request=dict, responses={200: dict, 401: dict, 409: dict, 422: dict})
    def post(self, request):
        raw_body = request.body
        if len(raw_body) > settings.WEBHOOK_MAX_BODY_BYTES:
            return _error("payload_too_large", "Webhook body exceeds size limit.",
                          status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, request)
        try:
            verify_signature(raw_body, request.headers.get("X-Webhook-Signature", ""))
        except SignatureError as exc:
            logger.warning("Rejected webhook: %s", exc)
            return _error("invalid_signature", str(exc), status.HTTP_401_UNAUTHORIZED, request)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return _error("invalid_json", "Body is not valid JSON.",
                          status.HTTP_400_BAD_REQUEST, request)
        if not isinstance(payload, dict) \
                or not isinstance(payload.get("id"), str) or not payload["id"] \
                or not isinstance(payload.get("type"), str) or not payload["type"]:
            return _error("invalid_payload", "Payload needs string 'id' and 'type'.",
                          status.HTTP_400_BAD_REQUEST, request)
        # Length caps match the DB columns: SQLite would silently accept
        # overlong values that PostgreSQL rejects with a 500.
        if len(payload["id"]) > 128 or len(payload["type"]) > 64:
            return _error("invalid_payload", "Payload 'id'/'type' too long.",
                          status.HTTP_400_BAD_REQUEST, request)

        provider = settings.WEBHOOK_PROVIDER_NAME
        provider_event_id = payload["id"]
        idempotency_key = request.headers.get("Idempotency-Key") or None
        if idempotency_key and len(idempotency_key) > 128:
            return _error("invalid_payload", "Idempotency-Key too long.",
                          status.HTTP_400_BAD_REQUEST, request)
        payload_hash = hashlib.sha256(raw_body).hexdigest()

        existing = self._find_existing(provider, provider_event_id, idempotency_key)
        if existing is not None:
            return self._duplicate_response(existing, payload_hash, request)

        try:
            with transaction.atomic():
                event = WebhookEvent.objects.create(
                    provider=provider,
                    provider_event_id=provider_event_id,
                    idempotency_key=idempotency_key,
                    event_type=payload["type"],
                    payload=payload,
                    payload_hash=payload_hash,
                    raw_body=raw_body.decode("utf-8", errors="replace"),
                    headers={
                        "x-webhook-signature-present": bool(
                            request.headers.get("X-Webhook-Signature")),
                        "idempotency-key": idempotency_key or "",
                        "content-type": request.headers.get("Content-Type", ""),
                        "user-agent": request.headers.get("User-Agent", "")[:200],
                    },
                )
        except IntegrityError:
            # Lost a concurrent-insert race: the unique constraint decided.
            existing = self._find_existing(provider, provider_event_id, idempotency_key)
            if existing is None:  # pragma: no cover - defensive
                return _error("conflict", "Concurrent duplicate; retry.",
                              status.HTTP_409_CONFLICT, request)
            return self._duplicate_response(existing, payload_hash, request)

        event = process_event(event, request_id=getattr(request, "request_id", ""))
        if event.status == WebhookEvent.Status.FAILED:
            return _event_response(event, duplicate=False,
                                   http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        return _event_response(event, duplicate=False)

    @staticmethod
    def _find_existing(provider, provider_event_id, idempotency_key):
        query = Q(provider_event_id=provider_event_id)
        if idempotency_key:
            query |= Q(idempotency_key=idempotency_key)
        return (WebhookEvent.objects.filter(provider=provider).filter(query)
                .order_by("id").first())

    @staticmethod
    def _duplicate_response(existing, payload_hash, request):
        if existing.payload_hash != payload_hash:
            return _error(
                "idempotency_conflict",
                "This event id / idempotency key was already used with a different payload.",
                status.HTTP_409_CONFLICT, request)
        if existing.status in (WebhookEvent.Status.FAILED,
                               WebhookEvent.Status.RECEIVED,
                               WebhookEvent.Status.PROCESSING):
            # Provider retry of an event that never posted (or a crash left
            # it RECEIVED): process now. process_event + unique entry
            # reference keep this exactly-once; PROCESSED/IGNORED stay no-op.
            existing = process_event(
                existing, request_id=getattr(request, "request_id", ""))
            if existing.status == WebhookEvent.Status.FAILED:
                return _event_response(
                    existing, duplicate=True,
                    http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        return _event_response(existing, duplicate=True)


class WebhookEventViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = WebhookEvent.objects.none()
    serializer_class = WebhookEventSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["provider_event_id", "event_type"]
    ordering_fields = ["received_at"]

    def get_queryset(self):
        qs = WebhookEvent.objects.all()
        if not self.request.user.is_staff:
            qs = qs.filter(owner=self.request.user)
        for param in ("status", "event_type"):
            value = self.request.query_params.get(param)
            if value:
                qs = qs.filter(**{param: value})
        return qs

    @action(detail=True, methods=["post"])
    def reprocess(self, request, pk=None):
        event = self.get_object()
        if event.status == WebhookEvent.Status.PROCESSED:
            return _event_response(event, duplicate=True)
        event = process_event(event, request_id=getattr(request, "request_id", ""))
        http_status = (status.HTTP_422_UNPROCESSABLE_ENTITY
                       if event.status == WebhookEvent.Status.FAILED else status.HTTP_200_OK)
        return _event_response(event, duplicate=False, http_status=http_status)
