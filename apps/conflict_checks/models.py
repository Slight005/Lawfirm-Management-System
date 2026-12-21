from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class ConflictStatus(models.TextChoices):
    PENDING_REVIEW = "PENDING_REVIEW", "Pending partner review"
    CLEAR = "CLEAR", "Clear"
    CONFLICT_CONFIRMED = "CONFLICT_CONFIRMED", "Conflict confirmed"


class ConflictCheck(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="conflict_checks",
    )
    prospective_client = models.ForeignKey(
        "clients.ProspectiveClient",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="conflict_checks",
    )
    client = models.ForeignKey(
        "clients.Client",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="conflict_checks",
    )
    subject_name = models.CharField(max_length=200)
    potential_matches = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=20,
        choices=ConflictStatus.choices,
        default=ConflictStatus.PENDING_REVIEW,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_conflict_checks",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reviewed_conflict_checks",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("firm", "status"), name="conflicts_firm_status"),
        ]

    def __str__(self):
        return f"{self.subject_name} - {self.get_status_display()}"
