from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@extend_schema(responses={200: dict})
@api_view(["GET"])
@permission_classes([AllowAny])
def health_live(request):
    return Response({"status": "ok"})


@extend_schema(responses={200: dict, 503: dict})
@api_view(["GET"])
@permission_classes([AllowAny])
def health_ready(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # noqa: BLE001 - readiness must report, not raise
        return Response({"status": "not_ready", "database": "unavailable"}, status=503)
    return Response({"status": "ready", "database": "ok"})


from rest_framework import filters as drf_filters  # noqa: E402
from rest_framework import serializers, viewsets  # noqa: E402

from .models import AuditLog  # noqa: E402


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = ["id", "action", "object_type", "object_id", "metadata",
                  "request_id", "created_at"]
        read_only_fields = fields


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AuditLog.objects.none()
    serializer_class = AuditLogSerializer
    filter_backends = [drf_filters.SearchFilter, drf_filters.OrderingFilter]
    search_fields = ["action", "object_type", "object_id"]
    ordering_fields = ["created_at"]

    def get_queryset(self):
        qs = AuditLog.objects.all()
        if not self.request.user.is_staff:
            qs = qs.filter(actor=self.request.user)
        action = self.request.query_params.get("action")
        if action:
            qs = qs.filter(action=action)
        return qs
