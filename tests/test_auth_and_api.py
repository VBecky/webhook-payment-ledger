import pytest
from django.core.cache import cache

from apps.ledger.models import Account, LedgerLine
from apps.ledger.services import get_or_create_system_accounts, post_entry
from tests.conftest import payment_payload, post_webhook

pytestmark = pytest.mark.django_db


def test_register_login_refresh_me(api):
    r = api.post("/api/v1/auth/register/", {
        "username": "newbie", "email": "newbie@example.com",
        "password": "strong-pass-123"}, format="json")
    assert r.status_code == 201, r.content
    assert "password" not in r.json()
    r = api.post("/api/v1/auth/login/", {
        "username": "newbie", "password": "strong-pass-123"}, format="json")
    assert r.status_code == 200
    tokens = r.json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert api.get("/api/v1/auth/me/").json()["username"] == "newbie"
    r = api.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]}, format="json")
    assert r.status_code == 200 and r.json()["access"]


def test_register_weak_password_rejected(api):
    r = api.post("/api/v1/auth/register/", {
        "username": "weak", "email": "weak@example.com", "password": "123"},
        format="json")
    assert r.status_code == 400
    assert "error" in r.json()


def test_register_duplicate_email_rejected(api, merchant):
    r = api.post("/api/v1/auth/register/", {
        "username": "clone", "email": merchant.email, "password": "strong-pass-123"},
        format="json")
    assert r.status_code == 400


def test_login_wrong_password_structured_error(api, merchant):
    r = api.post("/api/v1/auth/login/", {
        "username": "merchant", "password": "wrong"}, format="json")
    assert r.status_code == 401
    body = r.json()
    assert body["error"]["code"] and body["error"]["request_id"]


def test_unauthenticated_reads_rejected(api):
    for url in ["/api/v1/accounts/", "/api/v1/journal-entries/",
                "/api/v1/webhook-events/", "/api/v1/outbox-events/",
                "/api/v1/audit-logs/"]:
        assert api.get(url).status_code == 401, url


def test_health_endpoints(api):
    assert api.get("/api/v1/health/live/").json() == {"status": "ok"}
    r = api.get("/api/v1/health/ready/")
    assert r.status_code == 200 and r.json()["database"] == "ok"


def test_request_id_header_echoed(api):
    r = api.get("/api/v1/health/live/", HTTP_X_REQUEST_ID="req-test-1")
    assert r.headers["X-Request-Id"] == "req-test-1"
    r = api.get("/api/v1/health/live/")
    assert r.headers["X-Request-Id"]


def test_account_create_and_isolation(auth_api, merchant, other_user, api):
    r = auth_api.post("/api/v1/accounts/", {
        "code": "cash", "name": "Cash", "type": "ASSET", "currency": "etb"},
        format="json")
    assert r.status_code == 201, r.content
    assert r.json()["code"] == "CASH" and r.json()["currency"] == "ETB"
    assert r.json()["balance"] == "0.00"
    account_id = r.json()["id"]
    api.force_authenticate(other_user)
    assert api.get("/api/v1/accounts/").json()["count"] == 0
    assert api.get(f"/api/v1/accounts/{account_id}/").status_code == 404


def test_duplicate_account_code_same_owner_rejected(auth_api, merchant):
    Account.objects.create(owner=merchant, code="CASH", name="Cash", type="ASSET")
    r = auth_api.post("/api/v1/accounts/", {
        "code": "CASH", "name": "Cash 2", "type": "ASSET"}, format="json")
    assert r.status_code == 400


def test_staff_sees_all_accounts(api, staff, merchant):
    Account.objects.create(owner=merchant, code="CASH", name="Cash", type="ASSET")
    api.force_authenticate(staff)
    assert api.get("/api/v1/accounts/").json()["count"] == 1


def test_pagination_search_ordering_filter(auth_api, merchant):
    for i in range(5):
        Account.objects.create(owner=merchant, code=f"ACC{i}", name=f"Account {i}",
                               type="ASSET" if i % 2 == 0 else "EXPENSE")
    r = auth_api.get("/api/v1/accounts/?page_size=2")
    body = r.json()
    assert body["count"] == 5 and len(body["results"]) == 2 and body["next"]
    r = auth_api.get("/api/v1/accounts/?search=ACC3")
    assert r.json()["count"] == 1
    r = auth_api.get("/api/v1/accounts/?type=EXPENSE")
    assert r.json()["count"] == 2
    r = auth_api.get("/api/v1/accounts/?ordering=-code")
    assert r.json()["results"][0]["code"] == "ACC4"


def test_balances_cache_and_invalidation(auth_api, merchant, django_capture_on_commit_callbacks):
    cache.clear()
    clearing, revenue = get_or_create_system_accounts(merchant)
    r1 = auth_api.get("/api/v1/accounts/balances/")
    assert r1.json()["cached"] is False
    r2 = auth_api.get("/api/v1/accounts/balances/")
    assert r2.json()["cached"] is True
    with django_capture_on_commit_callbacks(execute=True):
        post_entry(owner=merchant, reference="cache-test",
                   lines=[(clearing, LedgerLine.Direction.DEBIT, "10.00"),
                          (revenue, LedgerLine.Direction.CREDIT, "10.00")])
    r3 = auth_api.get("/api/v1/accounts/balances/")
    assert r3.json()["cached"] is False
    balances = {a["code"]: a["balance"] for a in r3.json()["accounts"]}
    assert balances["MERCHANT_REVENUE_ETB"] == "10.00"


def test_openapi_schema_and_docs(api):
    r = api.get("/api/schema/")
    assert r.status_code == 200
    assert b"webhooks/payments" in r.content
    assert api.get("/api/docs/").status_code == 200


def test_audit_log_visible_to_owner_only(auth_api, api, merchant, other_user):
    post_webhook(api, payment_payload(merchant))
    r = auth_api.get("/api/v1/audit-logs/?action=webhook.processed")
    assert r.json()["count"] == 1
    api.force_authenticate(other_user)
    assert api.get("/api/v1/audit-logs/").json()["count"] == 0
