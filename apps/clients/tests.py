import tempfile
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from apps.accounts.models import Role, User
from apps.auditlog.models import AuditLog
from apps.documents.models import DocumentVersion
from apps.firms.models import Firm
from apps.conflict_checks.models import ConflictCheck, ConflictStatus
from apps.matters.models import (
    ChecklistTemplateItem,
    Matter,
    MatterAssignment,
    MatterChecklistItem,
    MatterStatus,
)

from .forms import ClientForm
from .models import (
    Client,
    ClientConsentRecord,
    ClientType,
    LeadStatus,
    LeadSource,
    ProspectiveClient,
)
from .services import (
    convert_prospective_client,
    save_client,
    save_prospective_client,
)


class ClientServiceTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Service Firm")
        self.manager = User.objects.create_user(
            "service-manager",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )

    def test_client_and_lead_references_are_sequenced(self):
        first_client = save_client(
            Client(firm=self.firm, name="Client One", client_type=ClientType.INDIVIDUAL)
        )
        second_client = save_client(
            Client(firm=self.firm, name="Client Two", client_type=ClientType.COMPANY)
        )
        lead = save_prospective_client(
            ProspectiveClient(
                firm=self.firm,
                name="Lead One",
                client_type=ClientType.INDIVIDUAL,
                source=LeadSource.REFERRAL,
            )
        )
        year = timezone.localdate().year

        self.assertEqual(first_client.reference_code, f"CL-{year}-0001")
        self.assertEqual(second_client.reference_code, f"CL-{year}-0002")
        self.assertEqual(lead.reference_code, f"LEAD-{year}-0001")

    def test_conversion_keeps_lead_and_can_only_happen_once(self):
        lead = save_prospective_client(
            ProspectiveClient(
                firm=self.firm,
                name="Prospective Client",
                client_type=ClientType.COMPANY,
                phone="+254712000001",
                email="lead@example.test",
            )
        )

        client, warnings = convert_prospective_client(lead.pk, user=self.manager)

        lead.refresh_from_db()
        self.assertEqual(warnings, [])
        self.assertEqual(client.name, lead.name)
        self.assertEqual(client.firm_id, self.firm.pk)
        self.assertEqual(lead.converted_client_id, client.pk)
        self.assertEqual(lead.status, LeadStatus.CONVERTED)
        self.assertIsNotNone(lead.converted_at)
        with self.assertRaises(ValidationError):
            convert_prospective_client(lead.pk, user=self.manager)
        self.assertEqual(ProspectiveClient.objects.count(), 1)
        self.assertEqual(Client.objects.count(), 1)

    def test_duplicate_contact_warning_is_advisory(self):
        save_client(
            Client(
                firm=self.firm,
                name="Existing Client",
                client_type=ClientType.INDIVIDUAL,
                phone="+254712000002",
                email="existing@example.test",
                id_or_registration_number="ID-123",
                kra_pin="A123456789B",
            )
        )
        form = ClientForm(
            data={
                "name": "Possible Duplicate",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "+254 712 000 002",
                "email": "EXISTING@example.test",
                "id_or_registration_number": "id 123",
                "kra_pin": "a123456789b",
                "address": "",
                "portal_user": "",
            },
            user=self.manager,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(any("ID or registration number" in warning for warning in form.duplicate_warnings))
        self.assertTrue(any("KRA PIN" in warning for warning in form.duplicate_warnings))
        self.assertTrue(any("phone number" in warning for warning in form.duplicate_warnings))
        self.assertTrue(any("email" in warning for warning in form.duplicate_warnings))

    def test_portal_user_must_belong_to_same_firm(self):
        other_firm = Firm.objects.create(name="Other Firm")
        other_portal_user = User.objects.create_user(
            "other-client",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=other_firm,
        )
        form = ClientForm(
            data={
                "name": "Portal Link Test",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "",
                "email": "",
                "id_or_registration_number": "",
                "kra_pin": "",
                "address": "",
                "portal_user": str(other_portal_user.pk),
            },
            user=self.manager,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("portal_user", form.errors)

    def test_client_phone_and_identifier_reject_invalid_characters(self):
        form = ClientForm(
            data={
                "name": "Invalid Contact",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "call +254712000001",
                "email": "",
                "id_or_registration_number": "ID<script>",
                "kra_pin": "",
                "address": "",
                "portal_user": "",
            },
            user=self.manager,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("phone", form.errors)
        self.assertIn("id_or_registration_number", form.errors)

    def test_identifier_cannot_normalize_to_an_empty_value(self):
        form = ClientForm(
            data={
                "name": "Invalid Identifier",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "",
                "email": "",
                "id_or_registration_number": "---",
                "kra_pin": "",
                "address": "",
                "portal_user": "",
            },
            user=self.manager,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("id_or_registration_number", form.errors)

    def test_client_service_rejects_malformed_phone_instead_of_sanitizing_it(self):
        client = Client(
            firm=self.firm,
            name="Malformed Contact",
            client_type=ClientType.INDIVIDUAL,
            phone="call +254712000001",
        )

        with self.assertRaises(ValidationError):
            save_client(client)

        self.assertFalse(Client.objects.filter(name="Malformed Contact").exists())

    def test_same_firm_client_portal_user_can_be_linked(self):
        portal_user = User.objects.create_user(
            "same-firm-client",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=self.firm,
        )
        form = ClientForm(
            data={
                "name": "Portal Link Test",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "",
                "email": "",
                "id_or_registration_number": "",
                "kra_pin": "",
                "address": "",
                "portal_user": str(portal_user.pk),
            },
            user=self.manager,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().portal_user_id, portal_user.pk)

    def test_client_form_uses_compact_inputs_and_address_fields(self):
        form = ClientForm(user=self.manager)

        self.assertEqual(form.fields["postal_address"].widget.attrs["rows"], 2)
        self.assertEqual(form.fields["physical_address"].widget.attrs["rows"], 3)
        self.assertEqual(
            form.fields["phone"].widget.attrs["class"],
            "max-w-xs",
        )
        self.assertEqual(
            form.fields["portal_user"].widget.attrs["class"],
            "max-w-md",
        )
        self.assertEqual(
            form.fields["portal_user"].empty_label,
            "No portal accounts available for this firm",
        )

    def test_super_admin_can_choose_visible_portal_accounts_before_firm_selection(
        self,
    ):
        super_admin = User.objects.create_user(
            "client-form-admin",
            password="Str0ng-pass!",
            role=Role.SUPER_ADMIN,
        )
        portal_user = User.objects.create_user(
            "visible-client",
            password="Str0ng-pass!",
            first_name="Visible",
            last_name="Client",
            email="visible@example.test",
            role=Role.CLIENT,
            firm=self.firm,
        )

        form = ClientForm(user=super_admin)

        self.assertIn(portal_user, form.fields["portal_user"].queryset)
        self.assertEqual(
            form.fields["portal_user"].label_from_instance(portal_user),
            "Visible Client (visible@example.test) - Service Firm",
        )
        self.assertEqual(
            form.fields["portal_user"].empty_label,
            "Select an account (optional)",
        )


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AdvocateIntakeViewTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Advocate Intake Firm")
        self.advocate = User.objects.create_user(
            "intake-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(self.advocate)
        self.url = reverse("clients:client-intake")
        self.valid_data = {
            "name": "Miriam Wanjiku",
            "phone": "0712345678",
            "email": "miriam.intake@example.test",
            "category": "GENERAL",
            "case_description": "Property boundary dispute",
            "other_parties": "Kamau Mwangi",
            "desired_outcome": "Resolve the boundary dispute",
            "previous_lawyers_or_cases": "",
            "occupation": "Teacher",
            "marital_status": "Married",
            "physical_address": "Nairobi",
            "postal_address": "P.O. Box 100",
            "consent_confirmed": "on",
        }

    def test_intake_form_has_live_contact_feedback_and_compact_address_fields(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="intake-phone-feedback"')
        self.assertContains(response, 'aria-live="polite"')
        self.assertContains(response, 'id="intake-email-format-error"')
        self.assertContains(response, 'pattern="[0-9]{10}"')
        self.assertContains(response, 'minlength="10" maxlength="10" required')
        self.assertContains(response, 'name="physical_address" rows="2"')
        self.assertContains(response, 'name="postal_address" rows="2"')

    def test_intake_rejects_phone_numbers_that_are_not_exactly_ten_digits(self):
        for phone in ("071234567", "07123456789"):
            with self.subTest(phone=phone):
                response = self.client.post(
                    self.url,
                    {**self.valid_data, "phone": phone},
                )

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Enter exactly 10 digits.")
                self.assertEqual(Client.objects.count(), 0)

    def test_intake_requires_client_email(self):
        response = self.client.post(
            self.url,
            {**self.valid_data, "email": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Email address is required.")
        self.assertEqual(Client.objects.count(), 0)

    def test_intake_rejects_malformed_client_email(self):
        response = self.client.post(
            self.url,
            {**self.valid_data, "email": "not-an-email"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid email address.")
        self.assertEqual(Client.objects.count(), 0)

    def test_view_creates_intake_records_and_sends_password_setup_email_after_commit(self):
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.post(self.url, self.valid_data)
            self.assertEqual(mail.outbox, [])

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(callbacks), 1)
        client_record = Client.objects.get(email=self.valid_data["email"])
        matter = Matter.objects.get(client=client_record)
        self.assertEqual(matter.status, MatterStatus.OPEN)
        portal_user = client_record.portal_user
        self.assertIsNotNone(portal_user)
        self.assertFalse(portal_user.has_usable_password())
        self.assertGreater(MatterChecklistItem.objects.filter(matter=matter).count(), 0)
        self.assertTrue(
            AuditLog.objects.filter(
                action="client.intake_created",
                object_id=str(client_record.pk),
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action="conflict_check.run",
                object_id=str(matter.conflict_check_id),
            ).exists()
        )
        consent = ClientConsentRecord.objects.get(client=client_record)
        self.assertEqual(consent.confirmed_by, self.advocate)
        self.assertEqual(consent.notice_version, "kenya-data-protection-act")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("set your lfms portal password", mail.outbox[0].subject.lower())
        self.assertIn("/account/set-password/", mail.outbox[0].body)
        self.assertNotIn("Str0ng-pass!", mail.outbox[0].body)

    def test_failure_during_conflict_check_rolls_back_intake_and_sends_no_email(self):
        with patch(
            "apps.clients.services.run_firm_conflict_check",
            side_effect=ValueError("simulated intake failure"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                with self.assertRaises(ValueError):
                    self.client.post(self.url, self.valid_data)

        self.assertEqual(Client.objects.count(), 0)
        self.assertEqual(Matter.objects.count(), 0)
        self.assertEqual(User.objects.filter(role=Role.CLIENT).count(), 0)
        self.assertEqual(ClientConsentRecord.objects.count(), 0)
        self.assertEqual(AuditLog.objects.count(), 0)
        self.assertEqual(mail.outbox, [])

    def test_view_upload_creates_hashed_document_version(self):
        template = ChecklistTemplateItem.objects.filter(category="").first()
        upload = SimpleUploadedFile(
            "identity.pdf",
            b"%PDF-1.4\nintake document\n%%EOF",
            content_type="application/pdf",
        )
        data = {
            **self.valid_data,
            f"checklist_{template.pk}": upload,
        }

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 302)
        item = MatterChecklistItem.objects.get(name=template.name)
        self.assertEqual(item.status, MatterChecklistItem.Status.RECEIVED)
        version = DocumentVersion.objects.get(document=item.document)
        self.assertEqual(len(version.sha256), 64)
        self.assertEqual(
            version.sha256,
            "134f630306e3028b5ad8534b5fa58894bc3fb2830b9097b911fb03028d80b202",
        )


class ClientAdvocateProfileTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.TemporaryDirectory()
        settings_override = override_settings(MEDIA_ROOT=self.media_dir.name)
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.addCleanup(self.media_dir.cleanup)

        self.firm = Firm.objects.create(name="Advocate Profile Firm")
        self.manager = User.objects.create_user(
            "profile-manager",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.advocate = User.objects.create_user(
            "profile-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client_record = save_client(
            Client(
                firm=self.firm,
                name="Profile Client",
                client_type=ClientType.INDIVIDUAL,
                phone="+254712000111",
                email="profile-client@example.test",
            )
        )
        conflict = ConflictCheck.objects.create(
            firm=self.firm,
            client=self.client_record,
            subject_name=self.client_record.name,
            status=ConflictStatus.CLEAR,
            created_by=self.manager,
        )
        matter = Matter(
            firm=self.firm,
            client=self.client_record,
            conflict_check=conflict,
            reference_code="MT-PROFILE-0001",
            title="Profile matter",
            created_by=self.manager,
            status=MatterStatus.ASSESSMENT,
        )
        matter.full_clean()
        matter.save()
        assignment = MatterAssignment(
            matter=matter,
            user=self.advocate,
            assigned_by=self.manager,
            active=True,
        )
        assignment.full_clean()
        assignment.save()
        self.checklist_item = MatterChecklistItem.objects.create(
            matter=matter,
            firm=self.firm,
            name="Title deed",
        )
        self.client.force_login(self.advocate)

    def test_advocate_can_edit_client_from_view_more_profile(self):
        detail_url = reverse(
            "clients:client-detail",
            kwargs={"pk": self.client_record.pk},
        )
        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse(
            "clients:client-update",
            kwargs={"pk": self.client_record.pk},
        ))

        update_response = self.client.post(
            reverse("clients:client-update", kwargs={"pk": self.client_record.pk}),
            {
                "name": "Updated Profile Client",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "+254712000222",
                "email": "profile-client@example.test",
                "address": "Updated address",
                "occupation": "Advocate",
                "marital_status": "Single",
                "physical_address": "Nairobi",
                "postal_address": "P.O. Box 22",
            },
        )
        self.assertEqual(update_response.status_code, 302)
        self.client_record.refresh_from_db()
        self.assertEqual(self.client_record.name, "Updated Profile Client")
        self.assertEqual(self.client_record.occupation, "Advocate")

    def test_advocate_can_upload_and_replace_missing_checklist_document(self):
        upload_url = reverse(
            "clients:checklist-upload",
            kwargs={"pk": self.checklist_item.pk},
        )
        file_data = b"%PDF-1.4\nproof document\n%%EOF"
        response = self.client.post(
            upload_url,
            {"file": SimpleUploadedFile("title-deed.pdf", file_data, content_type="application/pdf")},
        )
        self.assertEqual(response.status_code, 302)
        self.checklist_item.refresh_from_db()
        self.assertEqual(self.checklist_item.status, MatterChecklistItem.Status.RECEIVED)
        first_version = DocumentVersion.objects.get(document=self.checklist_item.document)
        self.assertEqual(len(first_version.sha256), 64)
        self.assertEqual(first_version.number, 1)

        response = self.client.post(
            upload_url,
            {"file": SimpleUploadedFile("updated-title-deed.pdf", file_data + b"replacement", content_type="application/pdf")},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.checklist_item.document.versions.count(), 2)


class ClientAccessTests(TestCase):
    def setUp(self):
        self.firm_a = Firm.objects.create(name="Access Firm A")
        self.firm_b = Firm.objects.create(name="Access Firm B")
        self.manager = User.objects.create_user(
            "access-manager",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm_a,
        )
        self.client_record = save_client(
            Client(
                firm=self.firm_b,
                name="Other Firm Client",
                client_type=ClientType.INDIVIDUAL,
                id_or_registration_number="ID-SECRET-123",
                kra_pin="PIN-SECRET-123",
            )
        )

    def test_user_cannot_open_another_firms_client_by_url(self):
        self.client.force_login(self.manager)
        response = self.client.get(
            reverse("clients:client-detail", kwargs={"pk": self.client_record.pk})
        )

        self.assertEqual(response.status_code, 404)
        invite_response = self.client.post(
            reverse(
                "clients:resend-client-password",
                kwargs={"pk": self.client_record.pk},
            )
        )
        self.assertEqual(invite_response.status_code, 404)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_existing_client_can_be_given_a_portal_account_and_login_email(self):
        client_record = save_client(
            Client(
                firm=self.firm_a,
                name="Invite Client",
                client_type=ClientType.INDIVIDUAL,
                email="invite-client@example.test",
            )
        )
        self.client.force_login(self.manager)

        detail_response = self.client.get(
            reverse("clients:client-detail", kwargs={"pk": client_record.pk})
        )
        self.assertContains(
            detail_response,
            "Create portal account and email login link",
        )
        response = self.client.post(
            reverse(
                "clients:resend-client-password",
                kwargs={"pk": client_record.pk},
            ),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        client_record.refresh_from_db()
        portal_user = client_record.portal_user
        self.assertEqual(portal_user.role, Role.CLIENT)
        self.assertEqual(portal_user.firm, self.firm_a)
        self.assertFalse(portal_user.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [client_record.email])
        self.assertIn("/account/set-password/", mail.outbox[0].body)
        self.assertIn("http://testserver/login/", mail.outbox[0].body)
        self.assertIn("Login email: invite-client@example.test", mail.outbox[0].body)
        self.assertContains(response, "Portal login setup link sent")

        setup_url = next(
            line
            for line in mail.outbox[0].body.splitlines()
            if "/account/set-password/" in line
        )
        self.client.logout()
        setup_response = self.client.get(urlsplit(setup_url).path, follow=True)
        self.assertContains(setup_response, "Set your password")
        password_setup_path = setup_response.request["PATH_INFO"]
        password_response = self.client.post(
            password_setup_path,
            {
                "new_password1": "Client-Login1!Secure",
                "new_password2": "Client-Login1!Secure",
            },
        )
        self.assertRedirects(password_response, reverse("login"))
        login_response = self.client.post(
            reverse("login"),
            {
                "username": "invite-client@example.test",
                "password": "Client-Login1!Secure",
            },
            follow=True,
        )
        self.assertContains(login_response, "My portal")
        self.assertContains(login_response, client_record.name)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_client_creation_creates_portal_account_and_sends_setup_link(self):
        self.client.force_login(self.manager)

        response = self.client.post(
            reverse("clients:client-create"),
            {
                "name": "New Portal Client",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "",
                "email": "new-portal-client@example.test",
                "id_or_registration_number": "",
                "kra_pin": "",
                "address": "",
                "portal_user": "",
            },
            follow=True,
        )

        client_record = Client.objects.get(name="New Portal Client")
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(client_record.portal_user_id)
        self.assertEqual(mail.outbox[0].to, [client_record.email])
        self.assertIn("/account/set-password/", mail.outbox[0].body)
        self.assertContains(response, "Portal login setup link sent")

    def test_clients_cannot_open_staff_client_pages_and_unassigned_advocate_sees_no_clients(self):
        portal_user = User.objects.create_user(
            "blocked-client",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=self.firm_a,
        )
        self.client.force_login(portal_user)
        self.assertEqual(self.client.get(reverse("clients:client-list")).status_code, 403)

        advocate = User.objects.create_user(
            "unassigned-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm_b,
        )
        self.client.force_login(advocate)
        response = self.client.get(reverse("clients:client-list"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.client_record.name)
        self.assertEqual(
            self.client.get(
                reverse("clients:client-detail", kwargs={"pk": self.client_record.pk})
            ).status_code,
            404,
        )

    def test_accountant_sees_billing_contact_but_not_identifiers(self):
        accountant = User.objects.create_user(
            "accountant-a",
            password="Str0ng-pass!",
            role=Role.ACCOUNTANT,
            firm=self.firm_b,
        )
        self.client.force_login(accountant)
        response = self.client.get(
            reverse("clients:client-detail", kwargs={"pk": self.client_record.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Billing contact")
        self.assertNotContains(response, "ID-SECRET-123")
        self.assertNotContains(response, "PIN-SECRET-123")
        self.assertEqual(
            self.client.get(
                reverse("clients:client-update", kwargs={"pk": self.client_record.pk})
            ).status_code,
            403,
        )

    def test_accountant_search_does_not_match_private_identifiers(self):
        accountant = User.objects.create_user(
            "accountant-search",
            password="Str0ng-pass!",
            role=Role.ACCOUNTANT,
            firm=self.firm_b,
        )
        self.client.force_login(accountant)

        response = self.client.get(
            reverse("clients:client-list"),
            {"q": "ID-SECRET-123"},
        )

        self.assertNotContains(response, self.client_record.name)
        self.assertContains(response, "No clients match")

    def test_client_role_cannot_open_lead_pages(self):
        client_user = User.objects.create_user(
            "client-portal-user",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=self.firm_a,
        )
        self.client.force_login(client_user)

        self.assertEqual(self.client.get(reverse("clients:lead-list")).status_code, 403)

    def test_staff_can_create_clients_and_leads(self):
        for role in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.SECRETARY, Role.LEGAL_ASSISTANT):
            user = User.objects.create_user(
                f"writer-{role.lower()}",
                password="Str0ng-pass!",
                role=role,
                firm=self.firm_a,
            )
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(reverse("clients:client-create")).status_code,
                200,
            )
            self.assertEqual(
                self.client.get(reverse("clients:lead-create")).status_code,
                200,
            )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_client_and_lead_create_and_edit_pages_save_records(self):
        self.client.force_login(self.manager)
        client_response = self.client.post(
            reverse("clients:client-create"),
            {
                "name": "Created Client",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "0712000000",
                "email": "created@example.test",
                "id_or_registration_number": "",
                "kra_pin": "",
                "address": "Nairobi",
                "portal_user": "",
            },
        )
        client_record = Client.objects.get(name="Created Client")
        portal_user = client_record.portal_user
        self.assertIsNotNone(portal_user)
        self.assertFalse(portal_user.has_usable_password())
        self.assertEqual(mail.outbox[0].to, [client_record.email])
        self.assertIn("/account/set-password/", mail.outbox[0].body)
        self.assertRedirects(
            client_response,
            reverse("clients:client-detail", kwargs={"pk": client_record.pk}),
        )

        client_update_response = self.client.post(
            reverse("clients:client-update", kwargs={"pk": client_record.pk}),
            {
                "name": "Updated Client",
                "client_type": ClientType.COMPANY,
                "phone": "",
                "email": "",
                "id_or_registration_number": "",
                "kra_pin": "",
                "address": "",
                "portal_user": str(portal_user.pk),
            },
        )
        client_record.refresh_from_db()
        self.assertRedirects(
            client_update_response,
            reverse("clients:client-detail", kwargs={"pk": client_record.pk}),
        )
        self.assertEqual(client_record.name, "Updated Client")

        lead_response = self.client.post(
            reverse("clients:lead-create"),
            {
                "name": "Created Lead",
                "client_type": ClientType.INDIVIDUAL,
                "phone": "",
                "email": "",
                "enquiry_summary": "Initial inquiry",
                "source": "REFERRAL",
                "status": LeadStatus.NEW,
            },
        )
        lead = ProspectiveClient.objects.get(name="Created Lead")
        self.assertRedirects(
            lead_response,
            reverse("clients:lead-detail", kwargs={"pk": lead.pk}),
        )

        lead_update_response = self.client.post(
            reverse("clients:lead-update", kwargs={"pk": lead.pk}),
            {
                "name": "Updated Lead",
                "client_type": ClientType.COMPANY,
                "phone": "",
                "email": "",
                "enquiry_summary": "Updated inquiry",
                "source": "WEBSITE",
                "status": LeadStatus.CONTACTED,
            },
        )
        lead.refresh_from_db()
        self.assertRedirects(
            lead_update_response,
            reverse("clients:lead-detail", kwargs={"pk": lead.pk}),
        )
        self.assertEqual(lead.name, "Updated Lead")

    def test_client_list_filters_and_paginates(self):
        for index in range(27):
            save_client(
                Client(
                    firm=self.firm_a,
                    name=f"Person {index:02d}",
                    client_type=(
                        ClientType.COMPANY if index == 26 else ClientType.INDIVIDUAL
                    ),
                )
            )
        self.client.force_login(self.manager)

        page = self.client.get(reverse("clients:client-list"))
        filtered = self.client.get(
            reverse("clients:client-list"),
            {"type": ClientType.COMPANY, "q": "Person"},
        )

        self.assertTrue(page.context["is_paginated"])
        self.assertEqual(page.context["paginator"].count, 27)
        self.assertEqual(filtered.context["paginator"].count, 1)

    def test_dashboard_counts_are_scoped_and_database_backed(self):
        save_client(
            Client(
                firm=self.firm_a,
                name="Firm A Client",
                client_type=ClientType.INDIVIDUAL,
            )
        )
        save_client(
            Client(
                firm=self.firm_b,
                name="Firm B Client",
                client_type=ClientType.INDIVIDUAL,
            )
        )
        ProspectiveClient.objects.create(
            firm=self.firm_a,
            reference_code="LEAD-TEST-0001",
            name="Firm A Lead",
            client_type=ClientType.INDIVIDUAL,
        )
        self.client.force_login(self.manager)

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.context["client_count"], 1)
        self.assertEqual(response.context["lead_count"], 1)
