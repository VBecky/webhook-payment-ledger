"""HMAC-SHA256 webhook signature verification.

Header format:  X-Webhook-Signature: t=<unix_seconds>,v1=<hex hmac>
Signed payload: f"{t}.".encode() + raw_body
Verification runs over the raw bytes (never re-serialised JSON), compares in
constant time, and rejects timestamps outside the tolerance window so a
captured request cannot be replayed later.
"""
import hashlib
import hmac
import re
import time

from django.conf import settings


class SignatureError(ValueError):
    pass


def sign_payload(raw_body: bytes, secret: str, timestamp: int | None = None) -> str:
    ts = int(timestamp if timestamp is not None else time.time())
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256)
    return f"t={ts},v1={mac.hexdigest()}"


def verify_signature(raw_body: bytes, header: str, secret: str | None = None,
                     tolerance: int | None = None, now: int | None = None) -> int:
    secret = settings.WEBHOOK_SIGNING_SECRET if secret is None else secret
    if not secret:
        raise SignatureError("Webhook signing secret is not configured.")
    if not header:
        raise SignatureError("Missing X-Webhook-Signature header.")
    parts = {}
    for chunk in header.split(","):
        if "=" not in chunk:
            raise SignatureError("Malformed X-Webhook-Signature header.")
        key, value = chunk.split("=", 1)
        key, value = key.strip(), value.strip()
        if key in parts or key not in {"t", "v1"}:
            # Duplicate/unknown keys are ambiguous (which t was signed?) --
            # fail closed instead of last-wins.
            raise SignatureError("Malformed X-Webhook-Signature header.")
        parts[key] = value
    if not re.fullmatch(r"[0-9a-f]{64}", parts.get("v1", "")):
        raise SignatureError("Malformed X-Webhook-Signature header.")
    try:
        timestamp = int(parts["t"])
        signature = parts["v1"]
    except (KeyError, ValueError):
        raise SignatureError("Malformed X-Webhook-Signature header.") from None
    tolerance = settings.WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS if tolerance is None else tolerance
    current = int(now if now is not None else time.time())
    if abs(current - timestamp) > tolerance:
        raise SignatureError("Webhook timestamp outside tolerance window (possible replay).")
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw_body,
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise SignatureError("Webhook signature mismatch.")
    return timestamp
