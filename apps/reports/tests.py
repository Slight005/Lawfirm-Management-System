from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.billing.services import create_invoice, record_payment
from apps.clients.models import Client, ClientType
from apps.clients.services import save_client
from apps.conflict_checks.models import ConflictStatus
from apps.conflict_checks.services import create_conflict_check, review_conflict_check
from apps.firms.models import Firm
from apps.matters.models import MatterStatus
from apps.matters.services import (
    approve_engagement,
    assign_matter,
    create_matter_assessment,
    submit_matter_for_approval,
)

from .selectors import report_data


class RoleReportTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Reports Firm")
        self.manager = User.objects.create_user(
            "reports-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.advocate = User.objects.create_user(
            "reports-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.accountant = User.objects.create_user(
            "reports-accountant",
            password="Str0ng-pass!",
            role=Role.ACCOUNTANT,
            firm=self.firm,
        )
        self.client_record = save_client(
            Client(firm=self.firm, name="Reports Client", client_type=ClientType.INDIVIDUAL)
        )
        conflict = create_conflict_check(
            firm=self.firm,
            subject_name=self.client_record.name,
            actor=self.manager,
            client=self.client_record,
        )
        conflict = review_conflict_check(
            check_id=conflict.pk,
            actor=self.manager,
            decision=ConflictStatus.CLEAR,
        )
        matter = create_matter_assessment(
            firm=self.firm,
            client=self.client_record,
            conflict_check=conflict,
            title="Reports matter",
            created_by=self.manager,
        )
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        self.matter = approve_engagement(matter_id=matter.pk, actor=self.manager)
        assign_matter(matter_id=self.matter.pk, user_id=self.advocate.pk, actor=self.manager)
        self.invoice = create_invoice(
            actor=self.manager,
            firm=self.firm,
            client=self.client_record,
            matter=self.matter,
            description="Report invoice",
            total=Decimal("1000.00"),
            issued_on=date(2026, 4, 1),
            due_on=date(2026, 4, 30),
        )
        record_payment(
            invoice_id=self.invoice.pk,
            actor=self.accountant,
            amount=Decimal("300.00"),
        )

    def test_role_report_values_are_scoped_and_database_backed(self):
        manager_data = report_data(self.manager)
        self.assertEqual(manager_data["matter_total"], 1)
        self.assertEqual(manager_data["invoice_total"], 1)
        self.assertEqual(manager_data["financial_totals"][0]["outstanding"], Decimal("700.00"))
        self.assertEqual(
            manager_data["matter_values"][list(MatterStatus.values).index(MatterStatus.OPEN)],
            1,
        )
        advocate_data = report_data(self.advocate)
        self.assertTrue(advocate_data["can_view_matters"])
        self.assertFalse(advocate_data["can_view_finance"])
        accountant_data = report_data(self.accountant)
        self.assertFalse(accountant_data["can_view_matters"])
        self.assertTrue(accountant_data["can_view_finance"])

    def test_report_view_is_role_restricted(self):
        client_user = User.objects.create_user(
            "reports-client",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=self.firm,
        )
        self.client.force_login(client_user)
        self.assertEqual(self.client.get(reverse("reports:home")).status_code, 403)
        self.client.force_login(self.manager)
        response = self.client.get(reverse("reports:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Financial totals")
        self.assertContains(response, "chart.umd.js")
