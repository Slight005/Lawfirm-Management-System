from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.models import Role
from apps.core.models import BaseModel


class ClientType(models.TextChoices):
    INDIVIDUAL = "INDIVIDUAL", "Individual"
    COMPANY = "COMPANY", "Company"


class LeadStatus(models.TextChoices):
    NEW = "NEW", "New"
    CONTACTED = "CONTACTED", "Contacted"
    QUALIFIED = "QUALIFIED", "Qualified"
    CONVERTED = "CONVERTED", "Converted"
    LOST = "LOST", "Lost"


class LeadSource(models.TextChoices):
    REFERRAL = "REFERRAL", "Referral"
    WEBSITE = "WEBSITE", "Website"
    PHONE = "PHONE", "Phone"
    WALK_IN = "WALK_IN", "Walk-in"
    OTHER = "OTHER", "Other"


class FirmScopedQuerySet(models.QuerySet):
    def for_user(self, user):
        if not getattr(user, "is_authenticated", False):
            return self.none()
        if user.role == Role.SUPER_ADMIN:
            return self
        if not user.firm_id:
            return self.none()
        return self.filter(firm_id=user.firm_id)


class FirmScopedManager(models.Manager.from_queryset(FirmScopedQuerySet)):
    pass


class ReferenceSequence(models.Model):
    prefix = models.CharField(max_length=8)
    year = models.PositiveSmallIntegerField()
    last_value = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("prefix", "year"),
                name="clients_reference_sequence_unique",
            )
        ]


class ProspectiveClient(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="prospective_clients",
    )
    reference_code = models.CharField(max_length=24, unique=True)
    name = models.CharField(max_length=200)
    client_type = models.CharField(max_length=12, choices=ClientType.choices)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    enquiry_summary = models.TextField(blank=True)
    source = models.CharField(
        max_length=12,
        choices=LeadSource.choices,
        default=LeadSource.OTHER,
    )
    status = models.CharField(
        max_length=12,
        choices=LeadStatus.choices,
        default=LeadStatus.NEW,
    )
    converted_client = models.OneToOneField(
        "clients.Client",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="source_lead",
    )
    converted_at = models.DateTimeField(null=True, blank=True)

    objects = FirmScopedManager()

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("firm", "status"), name="clients_lead_firm_status"),
            models.Index(fields=("firm", "name"), name="clients_lead_firm_name"),
        ]

    def clean(self):
        super().clean()
        if self.converted_client_id and self.converted_client.firm_id != self.firm_id:
            raise ValidationError(
                {"converted_client": "The converted client must belong to the same firm."}
            )
        if self.status == LeadStatus.CONVERTED and not self.converted_client_id:
            raise ValidationError(
                {"status": "A lead can only be marked converted through the conversion action."}
            )

    def __str__(self):
        return f"{self.reference_code} - {self.name}"


class Client(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="clients",
    )
    reference_code = models.CharField(max_length=24, unique=True)
    name = models.CharField(max_length=200)
    client_type = models.CharField(max_length=12, choices=ClientType.choices)
    id_or_registration_number = models.CharField(max_length=80, blank=True)
    kra_pin = models.CharField(max_length=20, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    occupation = models.CharField(max_length=200, blank=True)
    marital_status = models.CharField(max_length=30, blank=True)
    physical_address = models.TextField(blank=True)
    postal_address = models.TextField(blank=True)
    portal_user = models.OneToOneField(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="client_profile",
    )

    objects = FirmScopedManager()

    class Meta:
        ordering = ("name", "reference_code")
        indexes = [
            models.Index(fields=("firm", "name"), name="clients_client_firm_name"),
            models.Index(fields=("firm", "client_type"), name="clients_client_firm_type"),
        ]

    def clean(self):
        super().clean()
        if self.portal_user_id:
            if self.portal_user.role != Role.CLIENT:
                raise ValidationError(
                    {"portal_user": "The linked portal account must have the Client role."}
                )
            if self.portal_user.firm_id != self.firm_id:
                raise ValidationError(
                    {"portal_user": "The linked portal account must belong to the same firm."}
                )

    def __str__(self):
        return f"{self.reference_code} - {self.name}"


class ClientConsentRecord(BaseModel):
    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        related_name="consent_records",
    )
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="client_consent_records",
    )
    confirmed_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="confirmed_client_consents",
    )
    notice_version = models.CharField(max_length=80)

    class Meta:
        ordering = ("-created_at",)

    def clean(self):
        super().clean()
        if self.client_id and self.client.firm_id != self.firm_id:
            raise ValidationError({"client": "The consent record must belong to the client's firm."})
        if self.confirmed_by_id and self.confirmed_by.firm_id != self.firm_id:
            raise ValidationError({"confirmed_by": "The confirmer must belong to the client's firm."})
