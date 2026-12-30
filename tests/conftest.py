import json

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.webhooks.security import sign_payload

User = get_user_model()


@pytest.fixture
def merchant(db):
    return User.objects.create_user(
        username="merchant", email="merchant@example.com", password="strong-pass-123")


@pytest.fixture
def other_user(db):
    return User.objects.create_user(
        username="other", email="other@example.com", password="strong-pass-123")


@pytest.fixture
def staff(db):
    return User.objects.create_user(
        username="staff", email="staff@example.com", password="strong-pass-123",
        is_staff=True)


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def auth_api(api, merchant):
    api.force_authenticate(merchant)
    return api


def payment_payload(merchant, event_id="evt_1", amount="100.00", event_type="payment.succeeded",
                    currency="ETB", customer_email="buyer@example.com", reference="order-1"):
    return {
        "id": event_id,
        "type": event_type,
        "created": 1735689600,
        "data": {
            "merchant_id": merchant.pk,
            "amount": amount,
            "currency": currency,
            "reference": reference,
            "customer_email": customer_email,
        },
    }


def post_webhook(api, payload, idempotency_key=None, secret=None, timestamp=None,
                 signature=None):
    raw = json.dumps(payload).encode()
    headers = {"HTTP_X_WEBHOOK_SIGNATURE": signature or sign_payload(
        raw, secret or settings.WEBHOOK_SIGNING_SECRET, timestamp=timestamp)}
    if idempotency_key:
        headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
    return api.post("/api/v1/webhooks/payments/", data=raw,
                    content_type="application/json", **headers)
