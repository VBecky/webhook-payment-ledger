from .base import *  # noqa: F403,F401
from .base import BASE_DIR, env

DEBUG = True
DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": BASE_DIR / "db.sqlite3",
}}
# Local development only; production reads the secret from the environment.
WEBHOOK_SIGNING_SECRET = env("WEBHOOK_SIGNING_SECRET", "whsec_dev_only_change_me")
CELERY_TASK_ALWAYS_EAGER = env("CELERY_TASK_ALWAYS_EAGER", "true").lower() in {"1", "true", "yes"}
