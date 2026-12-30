import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
app = Celery("ledger")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.conf.beat_schedule = {
    "publish-pending-outbox": {
        "task": "apps.notifications.tasks.publish_pending_outbox",
        "schedule": 60.0,
    },
}
