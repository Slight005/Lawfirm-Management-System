from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.clients.models import Client, ClientType, ProspectiveClient
from apps.clients.services import save_client, save_prospective_client
from apps.firms.models import Firm

from .forms import ConflictCheckForm


class ConflictCheckChoicesTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Conflict Choice Firm")
        self.other_firm = Firm.objects.create(name="Other Conflict Firm")
        self.admin = User.objects.create_superuser(
            "conflict-choice-admin",
            password="Str0ng-pass!",
        )
        self.manager = User.objects.create_user(
            "conflict-choice-manager",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.client_record = save_client(
            Client(
                firm=self.firm,
                name="Example Client",
                client_type=ClientType.INDIVIDUAL,
            )
        )
        self.other_client = save_client(
            Client(
                firm=self.other_firm,
                name="Other Firm Client",
                client_type=ClientType.COMPANY,
            )
        )
        self.lead = save_prospective_client(
            ProspectiveClient(
                firm=self.firm,
                name="Example Prospective Client",
                client_type=ClientType.INDIVIDUAL,
            )
        )
        self.other_lead = save_prospective_client(
            ProspectiveClient(
                firm=self.other_firm,
                name="Other Firm Lead",
                client_type=ClientType.COMPANY,
            )
        )

    def test_super_admin_choices_are_filtered_by_selected_firm(self):
        form = ConflictCheckForm(
            data={
                "firm": str(self.firm.pk),
                "subject_name": "Example Client",
                "client": str(self.client_record.pk),
                "prospective_client": str(self.lead.pk),
            },
            user=self.admin,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(list(form.fields["client"].queryset), [self.client_record])
        self.assertEqual(
            list(form.fields["prospective_client"].queryset),
            [self.lead],
        )

    def test_super_admin_cannot_select_records_from_another_firm(self):
        form = ConflictCheckForm(
            data={
                "firm": str(self.firm.pk),
                "subject_name": "Example Client",
                "client": str(self.other_client.pk),
                "prospective_client": str(self.other_lead.pk),
            },
            user=self.admin,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("client", form.errors)
        self.assertIn("prospective_client", form.errors)

    def test_firm_staff_get_their_scoped_choices_without_a_firm_dropdown(self):
        form = ConflictCheckForm(user=self.manager)

        self.assertNotIn("firm", form.fields)
        self.assertEqual(list(form.fields["client"].queryset), [self.client_record])
        self.assertEqual(
            list(form.fields["prospective_client"].queryset),
            [self.lead],
        )

    def test_options_endpoint_returns_only_selected_firm_records(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("conflicts:options"),
            {"firm": str(self.firm.pk)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "clients": [
                    {
                        "id": str(self.client_record.pk),
                        "label": str(self.client_record),
                    }
                ],
                "prospective_clients": [
                    {"id": str(self.lead.pk), "label": str(self.lead)}
                ],
            },
        )

    def test_firm_staff_cannot_request_another_firms_options(self):
        self.client.force_login(self.manager)

        response = self.client.get(
            reverse("conflicts:options"),
            {"firm": str(self.other_firm.pk)},
        )

        self.assertEqual(response.status_code, 403)

    def test_options_endpoint_rejects_invalid_firm_id(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("conflicts:options"),
            {"firm": "not-a-uuid"},
        )

        self.assertEqual(response.status_code, 400)

    def test_options_endpoint_is_not_cacheable(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("conflicts:options"),
            {"firm": str(self.firm.pk)},
        )

        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_conflict_form_explains_firm_dependent_choices(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("conflicts:create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select a firm first")
        self.assertContains(response, "Choose a firm to load its client records.")
        self.assertContains(response, "conflict-check.js")
