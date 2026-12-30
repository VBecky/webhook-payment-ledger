from rest_framework.routers import DefaultRouter

from .views import OutboxEventViewSet

router = DefaultRouter()
router.register("outbox-events", OutboxEventViewSet, basename="outbox-events")
urlpatterns = router.urls
