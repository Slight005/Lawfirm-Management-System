import tempfile

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.clients.models import Client, ClientType
from apps.clients.services import save_client
from apps.conflict_checks.models import ConflictStatus
from apps.conflict_checks.services import create_conflict_check, review_conflict_check
from apps.firms.models import Firm
from apps.matters.services import (
    approve_engagement,
    assign_matter,
    create_matter_assessment,
    submit_matter_for_approval,
)

from .models import DocumentVisibility
from .services import add_document_version, create_document


class DocumentAccessTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.media_dir.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.addCleanup(self.media_dir.cleanup)
        self.firm = Firm.objects.create(name="Document Firm")
        self.manager = User.objects.create_user(
            "document-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.advocate = User.objects.create_user(
            "document-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        client = save_client(
            Client(firm=self.firm, name="Document Client", client_type=ClientType.INDIVIDUAL)
        )
        conflict = create_conflict_check(
            firm=self.firm,
            subject_name=client.name,
            actor=self.manager,
            client=client,
        )
        conflict = review_conflict_check(
            check_id=conflict.pk,
            actor=self.manager,
            decision=ConflictStatus.CLEAR,
        )
        matter = create_matter_assessment(
            firm=self.firm,
            client=client,
            conflict_check=conflict,
            title="Document matter",
            created_by=self.manager,
        )
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        self.matter = approve_engagement(matter_id=matter.pk, actor=self.manager)
        assign_matter(matter_id=self.matter.pk, user_id=self.advocate.pk, actor=self.manager)

    def upload(self, contents=b"first version"):
        return SimpleUploadedFile("brief.txt", contents, content_type="text/plain")

    def test_versions_are_numbered_and_immutable(self):
        document, first = create_document(
            actor=self.manager,
            matter=self.matter,
            title="Pleadings",
            visibility=DocumentVisibility.INTERNAL,
            uploaded_file=self.upload(),
        )
        second = add_document_version(
            document_id=document.pk,
            actor=self.manager,
            uploaded_file=self.upload(b"second"),
        )
        self.assertEqual((first.number, second.number), (1, 2))
        self.assertEqual(len(first.sha256), 64)
        first.notes = "changed"
        with self.assertRaises(ValidationError):
            first.save()
        with self.assertRaises(ValidationError):
            first.delete()
        with self.assertRaises(ValidationError):
            document.versions.create(
                number=3,
                file=self.upload(),
                sha256="",
                uploaded_by=self.manager,
            ).delete()

    def test_download_is_scoped_and_logged(self):
        document, version = create_document(
            actor=self.manager,
            matter=self.matter,
            title="Client instructions",
            visibility=DocumentVisibility.CLIENT_VISIBLE,
            uploaded_file=self.upload(b"download-me"),
        )
        self.client.force_login(self.advocate)
        response = self.client.get(reverse("documents:download", kwargs={"pk": version.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"download-me")
        self.assertEqual(version.download_logs.count(), 1)

        other_firm = Firm.objects.create(name="Other Document Firm")
        other_user = User.objects.create_user(
            "other-document-user",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=other_firm,
        )
        self.client.force_login(other_user)
        self.assertEqual(self.client.get(reverse("documents:detail", kwargs={"pk": document.pk})).status_code, 404)
        self.assertEqual(self.client.get(reverse("documents:download", kwargs={"pk": version.pk})).status_code, 404)
        self.assertEqual(version.download_logs.count(), 1)

    def test_unassigned_advocate_cannot_open_matter_document(self):
        other = User.objects.create_user(
            "unassigned-document-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        document, _version = create_document(
            actor=self.manager,
            matter=self.matter,
            title="Restricted",
            visibility=DocumentVisibility.INTERNAL,
            uploaded_file=self.upload(),
        )
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("documents:detail", kwargs={"pk": document.pk})).status_code, 404)
        with self.assertRaises(PermissionDenied):
            add_document_version(
                document_id=document.pk,
                actor=other,
                uploaded_file=self.upload(),
            )
