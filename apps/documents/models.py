import hashlib

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.models import Role
from apps.core.models import BaseModel


class DocumentVisibility(models.TextChoices):
    INTERNAL = "INTERNAL", "Internal"
    CLIENT_VISIBLE = "CLIENT_VISIBLE", "Client visible"


def version_upload_path(instance, filename):
    return f"matter-documents/{instance.document.matter_id}/{instance.document_id}/{filename}"


def personal_upload_path(instance, filename):
    return f"personal-documents/{instance.owner_id}/{filename}"


class Document(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="documents",
    )
    matter = models.ForeignKey(
        "matters.Matter",
        on_delete=models.PROTECT,
        related_name="documents",
    )
    title = models.CharField(max_length=200)
    visibility = models.CharField(
        max_length=20,
        choices=DocumentVisibility.choices,
        default=DocumentVisibility.INTERNAL,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_documents",
    )

    class Meta:
        ordering = ("title", "created_at")
        indexes = [models.Index(fields=("firm", "matter"), name="documents_firm_matter")]

    def clean(self):
        super().clean()
        if self.matter_id and self.matter.firm_id != self.firm_id:
            raise ValidationError({"matter": "The matter must belong to this firm."})

    def __str__(self):
        return f"{self.title} ({self.matter.reference_code})"


class DocumentVersion(BaseModel):
    document = models.ForeignKey(
        Document,
        on_delete=models.PROTECT,
        related_name="versions",
    )
    number = models.PositiveIntegerField()
    file = models.FileField(upload_to=version_upload_path, max_length=255)
    sha256 = models.CharField(max_length=64)
    notes = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_document_versions",
    )

    class Meta:
        ordering = ("-number",)
        constraints = [
            models.UniqueConstraint(
                fields=("document", "number"),
                name="documents_version_number_unique",
            )
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Document versions are immutable; upload a new version.")
        if self.file and not self.sha256:
            hasher = hashlib.sha256()
            for chunk in self.file.chunks():
                hasher.update(chunk)
            self.sha256 = hasher.hexdigest()
            self.file.seek(0)
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Document versions cannot be deleted.")

    def __str__(self):
        return f"{self.document.title} v{self.number}"


class DownloadLog(BaseModel):
    version = models.ForeignKey(
        DocumentVersion,
        on_delete=models.PROTECT,
        related_name="download_logs",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="document_downloads",
    )

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("version", "created_at"), name="documents_download_version")]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Download records are append-only.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Download records cannot be deleted.")


class PersonalDocument(BaseModel):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="personal_documents",
    )
    firm = models.ForeignKey(
        "firms.Firm",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="personal_documents",
    )
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to=personal_upload_path, max_length=255)

    class Meta:
        ordering = ("-created_at",)

    def clean(self):
        super().clean()
        if self.owner_id and self.owner.role in (Role.MANAGING_PARTNER, Role.SUPER_ADMIN):
            raise ValidationError({"owner": "Personal documents are not available to administrators."})
        if self.owner_id and self.owner.firm_id and self.owner.firm_id != self.firm_id:
            raise ValidationError({"firm": "The personal document must belong to the owner's firm."})
