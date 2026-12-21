from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class NotificationKind(models.TextChoices):
    DEADLINE_REMINDER = "DEADLINE_REMINDER", "Court deadline reminder"


class Notification(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="notifications",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="notifications",
    )
    schedule_item = models.ForeignKey(
        "scheduling.ScheduleItem",
        on_delete=models.PROTECT,
        related_name="notifications",
    )
    kind = models.CharField(max_length=24, choices=NotificationKind.choices)
    title = models.CharField(max_length=160)
    body = models.CharField(max_length=400)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("read_at", "-created_at")
        constraints = [
            models.UniqueConstraint(
                fields=("recipient", "schedule_item", "kind"),
                name="notify_user_schedule_kind",
            )
        ]
        indexes = [
            models.Index(fields=("recipient", "read_at", "created_at"), name="notify_user_read_date")
        ]

    def __str__(self):
        return f"{self.title} - {self.recipient}"
