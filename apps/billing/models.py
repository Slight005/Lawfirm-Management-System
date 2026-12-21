from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import BaseModel


class BillingSequence(models.Model):
    year = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=8)
    last_value = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("year", "kind"),
                name="billing_sequence_unique",
            )
        ]


class InvoiceStatus(models.TextChoices):
    UNPAID = "UNPAID", "Unpaid"
    PART_PAID = "PART_PAID", "Part paid"
    PAID = "PAID", "Paid"
    VOID = "VOID", "Void"


class Invoice(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    matter = models.ForeignKey(
        "matters.Matter",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    reference = models.CharField(max_length=24, unique=True)
    description = models.CharField(max_length=240)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="KES")
    issued_on = models.DateField()
    due_on = models.DateField()
    status = models.CharField(
        max_length=12,
        choices=InvoiceStatus.choices,
        default=InvoiceStatus.UNPAID,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_invoices",
    )

    class Meta:
        ordering = ("-issued_on", "-created_at")
        indexes = [
            models.Index(fields=("firm", "status", "due_on"), name="billing_invoice_firm_status"),
            models.Index(fields=("client", "issued_on"), name="billing_invoice_client_date"),
        ]

    def clean(self):
        super().clean()
        if self.total is not None and self.total <= Decimal("0.00"):
            raise ValidationError({"total": "Invoice total must be greater than zero."})
        if self.issued_on and self.due_on and self.due_on < self.issued_on:
            raise ValidationError({"due_on": "The due date cannot be before the issue date."})
        if self.client_id and self.client.firm_id != self.firm_id:
            raise ValidationError({"client": "The client must belong to this firm."})
        if self.matter_id and (
            self.matter.firm_id != self.firm_id
            or self.matter.client_id != self.client_id
        ):
            raise ValidationError({"matter": "The matter must belong to this client and firm."})

    @property
    def amount_paid(self):
        return self.payments.aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")

    @property
    def balance(self):
        return self.total - self.amount_paid

    def __str__(self):
        return self.reference


class InvoicePayment(BaseModel):
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_at = models.DateTimeField()
    method_reference = models.CharField(max_length=100, blank=True)
    notes = models.CharField(max_length=240, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_invoice_payments",
    )

    class Meta:
        ordering = ("-paid_at", "-created_at")
        indexes = [models.Index(fields=("invoice", "paid_at"), name="billing_payment_invoice_date")]

    def clean(self):
        super().clean()
        if self.amount is not None and self.amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Payment amount must be greater than zero."})


class Expense(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    matter = models.ForeignKey(
        "matters.Matter",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    description = models.CharField(max_length=240)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    incurred_on = models.DateField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_expenses",
    )

    class Meta:
        ordering = ("-incurred_on", "-created_at")
        indexes = [models.Index(fields=("firm", "incurred_on"), name="billing_expense_firm_date")]

    def clean(self):
        super().clean()
        if self.amount is not None and self.amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Expense amount must be greater than zero."})
        if self.matter_id and self.matter.firm_id != self.firm_id:
            raise ValidationError({"matter": "The matter must belong to this firm."})
