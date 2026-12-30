from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import PaymentWebhookView, WebhookEventViewSet

router = DefaultRouter()
router.register("webhook-events", WebhookEventViewSet, basename="webhook-events")

urlpatterns = [
    path("webhooks/payments/", PaymentWebhookView.as_view(), name="payment-webhook"),
    *router.urls,
]
