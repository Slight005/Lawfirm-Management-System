from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.models import Role
from apps.core.models import BaseModel


class ScheduleCategory(models.TextChoices):
    HEARING = "HEARING", "Hearing"
    COURT_DEADLINE = "COURT_DEADLINE", "Court deadline"
    APPOINTMENT = "APPOINTMENT", "Appointment"
    TASK = "TASK", "Task"


class ScheduleStatus(models.TextChoices):
    SCHEDULED = "SCHEDULED", "Scheduled"
    COMPLETED = "COMPLETED", "Completed"
    CANCELLED = "CANCELLED", "Cancelled"


class ScheduleItem(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="schedule_items",
    )
    item_type = models.CharField(max_length=20, choices=ScheduleCategory.choices)
    matter = models.ForeignKey(
        "matters.Matter",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="schedule_items",
    )
    title = models.CharField(max_length=200)
    scheduled_for = models.DateTimeField()
    location = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="schedule_items",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_schedule_items",
    )
    status = models.CharField(
        max_length=12,
        choices=ScheduleStatus.choices,
        default=ScheduleStatus.SCHEDULED,
    )
    visible_to_client = models.BooleanField(default=False)

    class Meta:
        ordering = ("scheduled_for", "created_at")
        indexes = [
            models.Index(
                fields=("firm", "item_type", "scheduled_for"),
                name="schedule_firm_type_date",
            ),
            models.Index(
                fields=("assigned_to", "status", "scheduled_for"),
                name="schedule_assignee_status",
            ),
        ]

    def clean(self):
        super().clean()
        if self.matter_id and self.matter.firm_id != self.firm_id:
            raise ValidationError({"matter": "The matter must belong to this firm."})
        if self.assigned_to_id and self.assigned_to.firm_id != self.firm_id:
            raise ValidationError(
                {"assigned_to": "The assignee must belong to this firm."}
            )
        if self.item_type == ScheduleCategory.TASK and not self.assigned_to_id:
            raise ValidationError({"assigned_to": "Tasks must have an assignee."})
        if self.item_type == ScheduleCategory.APPOINTMENT and not self.matter_id:
            raise ValidationError(
                {"matter": "Appointments must be linked to a client's matter."}
            )
        if self.item_type == ScheduleCategory.APPOINTMENT and not self.assigned_to_id:
            raise ValidationError(
                {"assigned_to": "Appointments must be assigned to an advocate."}
            )
        if (
            self.item_type == ScheduleCategory.APPOINTMENT
            and self.assigned_to_id
            and self.assigned_to.role != Role.ADVOCATE
        ):
            raise ValidationError(
                {"assigned_to": "Appointments must be assigned to an advocate."}
            )
        if (
            self.item_type in (ScheduleCategory.HEARING, ScheduleCategory.COURT_DEADLINE)
            and not self.matter_id
        ):
            raise ValidationError({"matter": "Select a matter for this court entry."})

    def __str__(self):
        return f"{self.get_item_type_display()}: {self.title}"
