from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import BaseModel


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Audit log entries are append-only.")

    def delete(self):
        raise ValidationError("Audit log entries are append-only.")


class AuditLogManager(models.Manager.from_queryset(AuditLogQuerySet)):
    pass


class AuditLog(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    action = models.CharField(max_length=80)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=64)
    metadata = models.JSONField(default=dict, blank=True)

    objects = AuditLogManager()

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("firm", "created_at"), name="audit_firm_created"),
            models.Index(fields=("actor", "created_at"), name="audit_actor_created"),
        ]

    def clean(self):
        super().clean()
        if self.actor_id and self.firm_id:
            if self.actor.role != "SUPER_ADMIN" and self.actor.firm_id != self.firm_id:
                raise ValidationError({"actor": "The actor must belong to this firm."})

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Audit log entries are append-only.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Audit log entries are append-only.")

    def __str__(self):
        return f"{self.created_at}: {self.action} {self.object_type} {self.object_id}"
