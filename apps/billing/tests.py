from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.clients.models import Client, ClientType
from apps.clients.services import save_client
from apps.firms.models import Firm

from .models import Expense, Invoice, InvoiceStatus
from .selectors import invoices_for_user
from .services import create_invoice, record_expense, record_payment


class BillingTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Billing Firm", currency="KES")
        self.manager = User.objects.create_user(
            "billing-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.accountant = User.objects.create_user(
            "billing-accountant",
            password="Str0ng-pass!",
            role=Role.ACCOUNTANT,
            firm=self.firm,
        )
        self.client_record = save_client(
            Client(firm=self.firm, name="Billing Client", client_type=ClientType.INDIVIDUAL)
        )
        self.invoice = create_invoice(
            actor=self.manager,
            firm=self.firm,
            client=self.client_record,
            description="Legal services",
            total=Decimal("10000.00"),
            issued_on=date(2026, 1, 1),
            due_on=date(2026, 1, 31),
        )

    def test_invoice_reference_and_partial_then_full_payments(self):
        self.assertRegex(self.invoice.reference, r"^INV-\d{4}-0001$")
        first = record_payment(
            invoice_id=self.invoice.pk,
            actor=self.accountant,
            amount=Decimal("2500.00"),
            method_reference="BANK-001",
        )
        self.invoice.refresh_from_db()
        self.assertEqual(first.amount, Decimal("2500.00"))
        self.assertEqual(self.invoice.status, InvoiceStatus.PART_PAID)
        self.assertEqual(self.invoice.balance, Decimal("7500.00"))

        record_payment(
            invoice_id=self.invoice.pk,
            actor=self.accountant,
            amount=Decimal("7500.00"),
        )
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, InvoiceStatus.PAID)
        self.assertEqual(self.invoice.balance, Decimal("0.00"))
        self.assertEqual(self.invoice.payments.count(), 2)

    def test_overpayment_rolls_back_without_creating_payment(self):
        with self.assertRaises(ValidationError):
            record_payment(
                invoice_id=self.invoice.pk,
                actor=self.accountant,
                amount=Decimal("10000.01"),
            )
        self.assertEqual(self.invoice.payments.count(), 0)
        self.assertEqual(self.invoice.status, InvoiceStatus.UNPAID)

    def test_firm_scope_and_role_enforcement(self):
        other_firm = Firm.objects.create(name="Another Billing Firm")
        other_client = save_client(
            Client(firm=other_firm, name="Other Billing Client", client_type=ClientType.INDIVIDUAL)
        )
        other_manager = User.objects.create_user(
            "other-billing-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=other_firm,
        )
        other_invoice = create_invoice(
            actor=other_manager,
            firm=other_firm,
            client=other_client,
            description="Other services",
            total=Decimal("500.00"),
            issued_on=date(2026, 2, 1),
            due_on=date(2026, 2, 10),
        )
        self.assertEqual(invoices_for_user(self.accountant).count(), 1)
        self.client.force_login(self.manager)
        self.assertEqual(
            self.client.get(reverse("billing:invoice-detail", kwargs={"pk": other_invoice.pk})).status_code,
            404,
        )
        advocate = User.objects.create_user(
            "billing-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        with self.assertRaises(PermissionDenied):
            record_payment(
                invoice_id=self.invoice.pk,
                actor=advocate,
                amount=Decimal("10.00"),
            )

    def test_expense_requires_positive_amount_and_firm_scope(self):
        expense = record_expense(
            actor=self.accountant,
            firm=self.firm,
            description="Court filing fee",
            amount=Decimal("1200.00"),
            incurred_on=date(2026, 1, 5),
        )
        self.assertEqual(expense.firm_id, self.firm.pk)
        with self.assertRaises(ValidationError):
            record_expense(
                actor=self.accountant,
                firm=self.firm,
                description="Invalid expense",
                amount=Decimal("0"),
                incurred_on=date(2026, 1, 5),
            )
        self.assertEqual(Expense.objects.count(), 1)
        self.assertEqual(Invoice.objects.count(), 1)
