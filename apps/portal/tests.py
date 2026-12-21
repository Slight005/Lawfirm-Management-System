from datetime import date
from decimal import Decimal
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.billing.services import create_invoice
from apps.clients.models import Client, ClientType
from apps.clients.services import save_client
from apps.conflict_checks.models import ConflictStatus
from apps.conflict_checks.services import create_conflict_check, review_conflict_check
from apps.documents.models import DocumentVisibility
from apps.documents.services import create_document
from apps.firms.models import Firm
from apps.matters.services import (
    approve_engagement,
    create_matter_assessment,
    submit_matter_for_approval,
)

from .models import MatterMessage, MatterMessageRead, MessageVisibility
from .services import create_message


class ClientPortalTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.media_dir.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.addCleanup(self.media_dir.cleanup)
        self.firm = Firm.objects.create(name="Portal Firm")
        self.manager = User.objects.create_user(
            "portal-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.portal_user = User.objects.create_user(
            "portal-client",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=self.firm,
        )
        self.client_record = save_client(
            Client(
                firm=self.firm,
                name="Portal Client",
                client_type=ClientType.COMPANY,
                portal_user=self.portal_user,
            )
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
            title="Portal matter",
            created_by=self.manager,
        )
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        self.matter = approve_engagement(matter_id=matter.pk, actor=self.manager)

    def upload(self):
        return SimpleUploadedFile("client-copy.txt", b"client copy", content_type="text/plain")

    def test_client_sees_only_own_client_visible_records(self):
        doc, _ = create_document(
            actor=self.manager,
            matter=self.matter,
            title="Client copy",
            visibility=DocumentVisibility.CLIENT_VISIBLE,
            uploaded_file=self.upload(),
        )
        create_document(
            actor=self.manager,
            matter=self.matter,
            title="Internal note",
            visibility=DocumentVisibility.INTERNAL,
            uploaded_file=self.upload(),
        )
        invoice = create_invoice(
            actor=self.manager,
            firm=self.firm,
            client=self.client_record,
            matter=self.matter,
            description="Portal invoice",
            total=Decimal("1250.00"),
            issued_on=date(2026, 3, 1),
            due_on=date(2026, 3, 31),
        )
        client_b = User.objects.create_user(
            "other-portal-client",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=self.firm,
        )
        other_client = save_client(
            Client(
                firm=self.firm,
                name="Other Portal Client",
                client_type=ClientType.INDIVIDUAL,
                portal_user=client_b,
            )
        )
        self.client.force_login(self.portal_user)
        response = self.client.get(reverse("portal:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.matter.reference_code)
        self.assertContains(response, doc.title)
        self.assertNotContains(response, "Internal note")
        self.assertContains(response, invoice.reference)
        self.assertNotContains(response, other_client.name)
        self.assertEqual(self.client.get(reverse("clients:client-list")).status_code, 403)
        self.assertRedirects(
            self.client.get(reverse("dashboard")),
            reverse("portal:home"),
        )

    def test_client_can_message_only_own_matter_and_never_set_internal_visibility(self):
        internal = create_message(
            actor=self.manager,
            matter=self.matter,
            body="Staff-only note",
            visibility=MessageVisibility.INTERNAL,
        )
        client_message = create_message(
            actor=self.portal_user,
            matter=self.matter,
            body="Please update me.",
        )
        self.assertEqual(client_message.visibility, MessageVisibility.CLIENT_VISIBLE)
        self.client.force_login(self.portal_user)
        list_response = self.client.get(reverse("portal:messages"))
        self.assertContains(list_response, "Please update me.")
        self.assertNotContains(list_response, "Staff-only note")
        form_response = self.client.get(
            reverse("portal:message-create", kwargs={"matter_id": self.matter.pk})
        )
        self.assertEqual(form_response.status_code, 200)
        self.assertNotContains(form_response, 'name="visibility"')

        other_firm = Firm.objects.create(name="Portal Other Firm")
        other_manager = User.objects.create_user(
            "portal-other-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=other_firm,
        )
        other_client = save_client(
            Client(firm=other_firm, name="No access", client_type=ClientType.INDIVIDUAL)
        )
        conflict = create_conflict_check(
            firm=other_firm,
            subject_name=other_client.name,
            actor=other_manager,
            client=other_client,
        )
        conflict = review_conflict_check(
            check_id=conflict.pk,
            actor=other_manager,
            decision=ConflictStatus.CLEAR,
        )
        other_matter = create_matter_assessment(
            firm=other_firm,
            client=other_client,
            conflict_check=conflict,
            title="Private matter",
            created_by=other_manager,
        )
        self.assertEqual(
            self.client.get(
                reverse("portal:message-create", kwargs={"matter_id": other_matter.pk})
            ).status_code,
            404,
        )
        self.assertNotEqual(internal.visibility, client_message.visibility)

    def test_post_creates_client_visible_message(self):
        self.client.force_login(self.portal_user)
        response = self.client.post(
            reverse("portal:message-create", kwargs={"matter_id": self.matter.pk}),
            {"body": "Could you send the next update?"},
        )
        self.assertRedirects(response, reverse("portal:messages"))
        message = MatterMessage.objects.get(body="Could you send the next update?")
        self.assertEqual(message.visibility, MessageVisibility.CLIENT_VISIBLE)

    def test_staff_can_reply_to_a_client_visible_message(self):
        original_message = create_message(
            actor=self.portal_user,
            matter=self.matter,
            body="Could you update me on the filing?",
        )
        self.client.force_login(self.manager)

        list_response = self.client.get(reverse("portal:messages"))

        self.assertContains(
            list_response,
            '<summary class="reply-disclosure-toggle">Reply</summary>',
        )
        self.assertContains(list_response, '<details class="reply-disclosure')
        self.assertContains(list_response, "Reply to this conversation")
        self.assertContains(
            list_response,
            f'name="reply_to" value="{original_message.pk}"',
        )
        response = self.client.post(
            reverse("portal:message-create", kwargs={"matter_id": self.matter.pk}),
            {
                "body": "The filing is being prepared.",
                "visibility": MessageVisibility.CLIENT_VISIBLE,
                "reply_to": str(original_message.pk),
            },
        )

        self.assertRedirects(response, reverse("portal:messages"))
        reply = MatterMessage.objects.get(body="The filing is being prepared.")
        self.assertEqual(reply.sender, self.manager)
        self.assertEqual(reply.visibility, MessageVisibility.CLIENT_VISIBLE)
        self.assertEqual(reply.reply_to, original_message)

        self.client.force_login(self.portal_user)
        portal_response = self.client.get(reverse("portal:messages"))
        self.assertEqual(len(portal_response.context["messages_list"]), 1)
        self.assertContains(portal_response, "Could you update me on the filing?")
        self.assertContains(portal_response, "The filing is being prepared.")

    def test_unread_message_badge_links_to_messages_and_clears_on_open(self):
        message = create_message(
            actor=self.portal_user,
            matter=self.matter,
            body="Please let me know the next step.",
        )
        self.client.force_login(self.manager)

        page_response = self.client.get(reverse("clients:client-list"))

        self.assertContains(page_response, 'aria-label="Matter messages, 1 unread"')
        self.assertContains(page_response, 'href="/portal/messages/"')
        self.assertNotContains(page_response, 'data-tooltip="Notifications"')
        self.assertEqual(
            self.client.get(reverse("portal:unread-counts")).json()["messages"],
            1,
        )

        inbox_response = self.client.get(reverse("portal:messages"))

        self.assertContains(inbox_response, "Please let me know the next step.")
        self.assertTrue(
            MatterMessageRead.objects.filter(
                message=message,
                reader=self.manager,
            ).exists()
        )
        self.assertEqual(
            self.client.get(reverse("portal:unread-counts")).json()["messages"],
            0,
        )
