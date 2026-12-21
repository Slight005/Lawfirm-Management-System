from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.accounts.models import Role
from apps.conflict_checks.models import ConflictStatus
from apps.core.models import BaseModel


class MatterStatus(models.TextChoices):
    ASSESSMENT = "ASSESSMENT", "Assessment"
    PENDING_APPROVAL = "PENDING_APPROVAL", "Pending engagement approval"
    PENDING_CONFLICT_REVIEW = "PENDING_CONFLICT_REVIEW", "Pending conflict review"
    OPEN = "OPEN", "Open"
    ON_HOLD = "ON_HOLD", "On hold"
    RESOLVED = "RESOLVED", "Resolved"
    CLOSED = "CLOSED", "Closed"


class MatterCategory(models.TextChoices):
    LAND_PROPERTY = "LAND_PROPERTY", "Land & Property"
    FAMILY_DIVORCE = "FAMILY_DIVORCE", "Family & Divorce"
    CRIMINAL_DEFENCE = "CRIMINAL_DEFENCE", "Criminal Defence"
    EMPLOYMENT = "EMPLOYMENT", "Employment"
    DEBT_RECOVERY = "DEBT_RECOVERY", "Debt Recovery"
    SUCCESSION = "SUCCESSION", "Succession"
    BUSINESS_CORPORATE = "BUSINESS_CORPORATE", "Business & Corporate"
    ACCIDENT_CLAIMS = "ACCIDENT_CLAIMS", "Accident Claims"
    GENERAL = "GENERAL", "General"


class MatterQuerySet(models.QuerySet):
    def for_user(self, user):
        if not getattr(user, "is_authenticated", False):
            return self.none()
        if user.role == Role.SUPER_ADMIN:
            return self
        if not user.firm_id:
            return self.none()
        queryset = self.filter(firm_id=user.firm_id)
        if user.role == Role.ADVOCATE:
            return queryset.filter(
                Q(responsible_advocate=user)
                | Q(assignments__user=user, assignments__active=True)
            ).distinct()
        if user.role == Role.LEGAL_ASSISTANT:
            return queryset.filter(assignments__user=user, assignments__active=True).distinct()
        if user.role == Role.MANAGING_PARTNER:
            return queryset
        return self.none()


class Matter(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="matters",
    )
    reference_code = models.CharField(max_length=24, unique=True)
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="matters",
    )
    conflict_check = models.ForeignKey(
        "conflict_checks.ConflictCheck",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="matters",
    )
    title = models.CharField(max_length=200)
    practice_area = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=40,
        choices=MatterCategory.choices,
        blank=True,
    )
    case_description = models.TextField(blank=True)
    other_parties = models.TextField(blank=True)
    desired_outcome = models.TextField(blank=True)
    previous_lawyers_or_cases = models.TextField(blank=True)
    responsible_advocate = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="responsible_matters",
    )
    status = models.CharField(
        max_length=30,
        choices=MatterStatus.choices,
        default=MatterStatus.ASSESSMENT,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_matters",
    )
    engagement_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approved_matters",
    )
    engagement_approved_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="closed_matters",
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    closure_reason = models.TextField(blank=True)

    objects = MatterQuerySet.as_manager()

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("firm", "status"), name="matters_firm_status"),
            models.Index(fields=("firm", "client"), name="matters_firm_client"),
        ]

    def clean(self):
        super().clean()
        if self.client_id and self.client.firm_id != self.firm_id:
            raise ValidationError({"client": "The client must belong to the same firm."})
        if self.conflict_check_id and self.conflict_check.firm_id != self.firm_id:
            raise ValidationError(
                {"conflict_check": "The conflict check must belong to the same firm."}
            )
        if self.responsible_advocate_id:
            if self.responsible_advocate.firm_id != self.firm_id:
                raise ValidationError(
                    {"responsible_advocate": "The responsible advocate must belong to the matter's firm."}
                )
            if self.responsible_advocate.role != Role.ADVOCATE:
                raise ValidationError(
                    {"responsible_advocate": "The responsible person must be an Advocate."}
                )
        if self.status == MatterStatus.OPEN:
            if not self.engagement_approved_by_id and not self.opened_at:
                raise ValidationError("A matter cannot be open without engagement approval.")
            if not self.conflict_check or self.conflict_check.status != ConflictStatus.CLEAR:
                raise ValidationError("A matter cannot open before conflict clearance.")
        if self.status == MatterStatus.CLOSED and not self.closed_at:
            raise ValidationError("A closed matter must have a closure timestamp.")

    def __str__(self):
        return f"{self.reference_code} - {self.title}"


class MatterAssignment(BaseModel):
    matter = models.ForeignKey(
        Matter,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="matter_assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="made_matter_assignments",
    )
    assignment_role = models.CharField(max_length=30, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("matter", "user"),
                name="matters_assignment_unique_user",
            )
        ]
        indexes = [
            models.Index(fields=("user", "active"), name="matters_assignment_user_active"),
        ]

    def clean(self):
        super().clean()
        if self.user_id and self.matter_id:
            if self.user.firm_id != self.matter.firm_id:
                raise ValidationError({"user": "The assignee must belong to the matter's firm."})
            if self.user.role not in (Role.ADVOCATE, Role.LEGAL_ASSISTANT):
                raise ValidationError(
                    {"user": "Only advocates and legal assistants can be assigned to matters."}
                )

    def __str__(self):
        return f"{self.user} - {self.matter}"


class ChecklistTemplateItem(BaseModel):
    category = models.CharField(max_length=40, blank=True)
    name = models.CharField(max_length=200)
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("sort_order", "name")
        indexes = [models.Index(fields=("category", "active", "sort_order"), name="checklist_template_idx")]

    def __str__(self):
        return self.name


class MatterChecklistItem(BaseModel):
    class Status(models.TextChoices):
        MISSING = "MISSING", "Missing"
        RECEIVED = "RECEIVED", "Received"

    matter = models.ForeignKey(
        Matter,
        on_delete=models.PROTECT,
        related_name="checklist_items",
    )
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="matter_checklist_items",
    )
    name = models.CharField(max_length=200)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.MISSING,
    )
    document = models.ForeignKey(
        "documents.Document",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="checklist_items",
    )

    class Meta:
        ordering = ("created_at",)

    def clean(self):
        super().clean()
        if self.firm_id != self.matter.firm_id:
            raise ValidationError({"firm": "The checklist item must belong to the matter's firm."})
        if self.document_id and self.document.firm_id != self.firm_id:
            raise ValidationError({"document": "The document must belong to the same firm."})


class CaseUpdate(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="case_updates",
    )
    matter = models.ForeignKey(
        Matter,
        on_delete=models.PROTECT,
        related_name="case_updates",
    )
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    visible_to_client = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_case_updates",
    )

    class Meta:
        ordering = ("-created_at",)

    def clean(self):
        super().clean()
        if self.matter_id and self.matter.firm_id != self.firm_id:
            raise ValidationError({"matter": "The case update must belong to the matter's firm."})
