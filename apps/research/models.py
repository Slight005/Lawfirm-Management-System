from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class ResearchEntry(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="research_entries",
    )
    title = models.CharField(max_length=240)
    topic = models.CharField(max_length=120, blank=True)
    jurisdiction = models.CharField(max_length=100, blank=True)
    citation = models.CharField(max_length=240, blank=True)
    source_url = models.URLField(blank=True)
    source_name = models.CharField(max_length=200, blank=True)
    content = models.TextField()
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="research_entries",
    )

    class Meta:
        ordering = ("title",)
        indexes = [
            models.Index(fields=("firm", "topic"), name="research_firm_topic"),
        ]

    def __str__(self):
        return self.title
