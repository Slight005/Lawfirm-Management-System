from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.auditlog.services import record_audit_event
from .models import (
    BillingSequence,
    Expense,
    Invoice,
    InvoicePayment,
    InvoiceStatus,
)
from .selectors import invoices_for_user


FINANCE_ROLES = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ACCOUNTANT)


def _next_reference(*, kind):
    year = timezone.localdate().year
    sequence, _ = BillingSequence.objects.get_or_create(
        year=year,
        kind=kind,
    )
    sequence = BillingSequence.objects.select_for_update().get(pk=sequence.pk)
    sequence.last_value += 1
    sequence.save(update_fields=("last_value",))
    return f"{kind}-{year}-{sequence.last_value:04d}"


def _require_firm(actor, firm):
    if actor.role not in FINANCE_ROLES:
        raise PermissionDenied
    if firm is None or (
        actor.role != Role.SUPER_ADMIN
        and (not actor.firm_id or actor.firm_id != firm.pk)
    ):
        raise PermissionDenied


@transaction.atomic
def create_invoice(
    *,
    actor,
    firm,
    client,
    description,
    total,
    issued_on,
    due_on,
    matter=None,
):
    _require_firm(actor, firm)
    if client.firm_id != firm.pk:
        raise ValidationError("The client must belong to this firm.")
    if matter and (matter.firm_id != firm.pk or matter.client_id != client.pk):
        raise ValidationError("The matter must belong to this client and firm.")
    invoice = Invoice(
        firm=firm,
        client=client,
        matter=matter,
        reference=_next_reference(kind="INV"),
        description=description.strip(),
        total=total,
        currency=firm.currency,
        issued_on=issued_on,
        due_on=due_on,
        created_by=actor,
    )
    invoice.full_clean()
    invoice.save()
    record_audit_event(
        actor=actor,
        firm=firm,
        action="invoice.created",
        object_type="Invoice",
        object_id=invoice.pk,
        metadata={"reference": invoice.reference, "currency": invoice.currency},
    )
    return invoice


@transaction.atomic
def record_payment(
    *,
    invoice_id,
    actor,
    amount,
    paid_at=None,
    method_reference="",
    notes="",
):
    if actor.role not in FINANCE_ROLES:
        raise PermissionDenied
    invoice = invoices_for_user(actor).select_for_update().get(pk=invoice_id)
    if invoice.status == InvoiceStatus.VOID:
        raise ValidationError("Payments cannot be recorded for a void invoice.")
    amount = Decimal(amount)
    if amount <= Decimal("0.00"):
        raise ValidationError("Payment amount must be greater than zero.")
    balance = invoice.balance
    if amount > balance:
        raise ValidationError("Payment cannot exceed the outstanding balance.")
    payment = InvoicePayment(
        invoice=invoice,
        amount=amount,
        paid_at=paid_at or timezone.now(),
        method_reference=method_reference.strip(),
        notes=notes.strip(),
        recorded_by=actor,
    )
    payment.full_clean()
    payment.save()
    invoice.status = (
        InvoiceStatus.PAID
        if amount == balance
        else InvoiceStatus.PART_PAID
    )
    invoice.save(update_fields=("status", "updated_at"))
    record_audit_event(
        actor=actor,
        firm=invoice.firm,
        action="invoice.payment_recorded",
        object_type="Invoice",
        object_id=invoice.pk,
        metadata={"payment_id": str(payment.pk), "status": invoice.status},
    )
    return payment


@transaction.atomic
def record_expense(*, actor, firm, description, amount, incurred_on, matter=None):
    _require_firm(actor, firm)
    if matter and matter.firm_id != firm.pk:
        raise ValidationError("The matter must belong to this firm.")
    expense = Expense(
        firm=firm,
        matter=matter,
        description=description.strip(),
        amount=amount,
        incurred_on=incurred_on,
        recorded_by=actor,
    )
    expense.full_clean()
    expense.save()
    record_audit_event(
        actor=actor,
        firm=firm,
        action="expense.recorded",
        object_type="Expense",
        object_id=expense.pk,
        metadata={"currency": firm.currency},
    )
    return expense
