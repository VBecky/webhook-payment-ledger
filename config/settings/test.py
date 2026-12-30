from .base import *  # noqa: F403,F401

DEBUG = False
SECRET_KEY = "test-only-secret-key-at-least-32-bytes-long"
DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": ":memory:",
}}
WEBHOOK_SIGNING_SECRET = "whsec_test_only_secret"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {  # noqa: F405
    "webhook": "10000/min", "auth": "10000/min", "user": "10000/min"}}
