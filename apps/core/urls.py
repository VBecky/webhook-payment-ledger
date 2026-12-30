from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import AuditLogViewSet, health_live, health_ready

router = DefaultRouter()
router.register("audit-logs", AuditLogViewSet, basename="audit-logs")

urlpatterns = [
    path("health/live/", health_live, name="health-live"),
    path("health/ready/", health_ready, name="health-ready"),
    *router.urls,
]
