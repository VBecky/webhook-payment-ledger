from django.conf import settings
from django.db import models


class ImmutableAuditError(Exception):
    pass


class ImmutableAuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableAuditError("Audit log is append-only (queryset update).")

    def delete(self):
        raise ImmutableAuditError("Audit log is append-only (queryset delete).")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableAuditError("Audit log is append-only (bulk_update).")


class AuditLog(models.Model):
    """Append-only record of money-relevant actions (who/what/when)."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="audit_logs")
    action = models.CharField(max_length=64, db_index=True)
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64)
    metadata = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = ImmutableAuditQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if self.pk is not None and AuditLog.objects.filter(pk=self.pk).exists():
            raise ImmutableAuditError("Audit log is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableAuditError("Audit log is append-only.")

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.action} {self.object_type}:{self.object_id}"


def log_audit(action, object_type, object_id, actor=None, metadata=None, request_id=""):
    return AuditLog.objects.create(
        action=action, object_type=object_type, object_id=str(object_id),
        actor=actor, metadata=metadata or {}, request_id=request_id or "")
