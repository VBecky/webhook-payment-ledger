from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403,F401
from .base import env, env_bool

DEBUG = False
if not env("DJANGO_SECRET_KEY"):
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set in production.")
if not env("WEBHOOK_SIGNING_SECRET"):
    raise ImproperlyConfigured("WEBHOOK_SIGNING_SECRET must be set in production.")

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": env("POSTGRES_DB", "ledger"),
    "USER": env("POSTGRES_USER", "ledger"),
    "PASSWORD": env("POSTGRES_PASSWORD", ""),
    "HOST": env("POSTGRES_HOST", "postgres"),
    "PORT": env("POSTGRES_PORT", "5432"),
    "CONN_MAX_AGE": 60,
    "OPTIONS": {"connect_timeout": 10},
}}
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
CELERY_TASK_ALWAYS_EAGER = False
