from django.utils import timezone
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import OutboxEvent
from .serializers import OutboxEventSerializer
from .services import deliver_outbox


class OutboxEventViewSet(viewsets.ReadOnlyModelViewSet):
    """Outbox + dead-letter visibility for the owner (staff see all)."""
    queryset = OutboxEvent.objects.none()
    serializer_class = OutboxEventSerializer
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ["created_at", "available_at"]

    def get_queryset(self):
        qs = OutboxEvent.objects.all()
        if not self.request.user.is_staff:
            qs = qs.filter(owner=self.request.user)
        status_filter = self.request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return qs

    @action(detail=False, methods=["get"], url_path="dead-letter")
    def dead_letter(self, request):
        qs = self.get_queryset().filter(status=OutboxEvent.Status.DEAD_LETTER)
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(OutboxEventSerializer(page, many=True).data)

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        event = self.get_object()
        if event.status == OutboxEvent.Status.DEAD_LETTER:
            # Manual operator retry resets the attempt budget.
            OutboxEvent.objects.filter(pk=event.pk).update(
                status=OutboxEvent.Status.PENDING, attempts=0,
                available_at=timezone.now(), last_error="")
        event = deliver_outbox(event.pk, force=True)  # operator action
        return Response(OutboxEventSerializer(event).data, status=status.HTTP_200_OK)
