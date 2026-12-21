from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.clients.models import Client, ClientType
from apps.clients.selectors import clients_for_user
from apps.clients.services import save_client
from apps.conflict_checks.models import ConflictStatus
from apps.conflict_checks.services import create_conflict_check, review_conflict_check
from apps.firms.models import Firm

from .models import Matter, MatterAssignment, MatterStatus
from .services import (
    approve_engagement,
    assign_matter,
    close_matter,
    create_matter_assessment,
    submit_matter_for_approval,
)


class MatterWorkflowTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Matter Firm")
        self.manager = User.objects.create_user(
            "matter-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.client_record = save_client(
            Client(
                firm=self.firm,
                name="Matter Client",
                client_type=ClientType.COMPANY,
            )
        )
        self.check = create_conflict_check(
            firm=self.firm,
            subject_name=self.client_record.name,
            actor=self.manager,
            client=self.client_record,
        )

    def clear_conflict(self):
        self.check = review_conflict_check(
            check_id=self.check.pk,
            actor=self.manager,
            decision=ConflictStatus.CLEAR,
            notes="Reviewed for intake.",
        )
        return self.check

    def create_assessment(self):
        return create_matter_assessment(
            firm=self.firm,
            client=self.client_record,
            conflict_check=self.check,
            title="Commercial lease review",
            practice_area="Commercial",
            created_by=self.manager,
        )

    def test_conflict_check_requires_partner_decision_and_keeps_match_snapshot(self):
        self.assertEqual(self.check.status, ConflictStatus.PENDING_REVIEW)
        self.assertEqual(
            self.check.potential_matches,
            [{"reference_code": self.client_record.reference_code, "name": self.client_record.name}],
        )
        assistant = User.objects.create_user(
            "matter-assistant",
            password="Str0ng-pass!",
            role=Role.LEGAL_ASSISTANT,
            firm=self.firm,
        )
        with self.assertRaises(PermissionDenied):
            review_conflict_check(
                check_id=self.check.pk,
                actor=assistant,
                decision=ConflictStatus.CLEAR,
            )

        reviewed = self.clear_conflict()
        self.assertEqual(reviewed.status, ConflictStatus.CLEAR)
        self.assertEqual(reviewed.reviewed_by_id, self.manager.pk)
        self.assertIsNotNone(reviewed.reviewed_at)

    def test_assessment_requires_cleared_conflict_and_approval_before_open(self):
        with self.assertRaises(ValidationError):
            self.create_assessment()

        self.clear_conflict()
        matter = self.create_assessment()
        self.assertTrue(matter.reference_code.startswith("MT-"))
        self.assertEqual(matter.status, MatterStatus.ASSESSMENT)

        with self.assertRaises(ValidationError):
            Matter(
                firm=self.firm,
                client=self.client_record,
                conflict_check=self.check,
                title="Unapproved open matter",
                reference_code="MT-UNAPPROVED",
                created_by=self.manager,
                status=MatterStatus.OPEN,
            ).full_clean()

        pending = submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        self.assertEqual(pending.status, MatterStatus.PENDING_APPROVAL)
        opened = approve_engagement(matter_id=matter.pk, actor=self.manager)
        self.assertEqual(opened.status, MatterStatus.OPEN)
        self.assertEqual(opened.engagement_approved_by_id, self.manager.pk)
        self.assertIsNotNone(opened.opened_at)

    def test_assignment_scopes_advocate_and_closure_requires_reason(self):
        self.clear_conflict()
        matter = self.create_assessment()
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        approve_engagement(matter_id=matter.pk, actor=self.manager)
        advocate = User.objects.create_user(
            "assigned-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        assignment = assign_matter(
            matter_id=matter.pk,
            user_id=advocate.pk,
            actor=self.manager,
            assignment_role="Lead counsel",
        )
        self.assertEqual(assignment.user_id, advocate.pk)
        self.assertEqual(
            Matter.objects.for_user(advocate).values_list("pk", flat=True).get(),
            matter.pk,
        )
        self.assertEqual(
            clients_for_user(advocate).values_list("pk", flat=True).get(),
            self.client_record.pk,
        )
        with self.assertRaises(ValidationError):
            close_matter(matter_id=matter.pk, actor=self.manager, reason="  ")

        closed = close_matter(
            matter_id=matter.pk,
            actor=self.manager,
            reason="Engagement concluded.",
        )
        self.assertEqual(closed.status, MatterStatus.CLOSED)
        self.assertEqual(closed.closure_reason, "Engagement concluded.")
        self.assertIsNotNone(closed.closed_at)
        self.assertEqual(MatterAssignment.objects.filter(matter=matter).count(), 1)

    def test_assignment_must_be_same_firm_and_permitted_role(self):
        self.clear_conflict()
        matter = self.create_assessment()
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        approve_engagement(matter_id=matter.pk, actor=self.manager)
        other_firm = Firm.objects.create(name="Other Matter Firm")
        other_advocate = User.objects.create_user(
            "other-firm-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=other_firm,
        )
        with self.assertRaises(ValidationError):
            assign_matter(
                matter_id=matter.pk,
                user_id=other_advocate.pk,
                actor=self.manager,
            )

    def test_assignment_post_view_saves_same_firm_assignment(self):
        self.clear_conflict()
        matter = self.create_assessment()
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        approve_engagement(matter_id=matter.pk, actor=self.manager)
        advocate = User.objects.create_user(
            "assignment-post-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("matters:assign", kwargs={"pk": matter.pk}),
            {"user": str(advocate.pk), "assignment_role": "Review counsel"},
        )
        self.assertRedirects(
            response,
            reverse("matters:detail", kwargs={"pk": matter.pk}),
        )
        self.assertTrue(
            matter.assignments.filter(user=advocate, active=True).exists()
        )

    def test_manager_cannot_open_matter_from_another_firm_by_url(self):
        other_firm = Firm.objects.create(name="Another Firm")
        other_manager = User.objects.create_user(
            "another-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=other_firm,
        )
        self.clear_conflict()
        matter = self.create_assessment()
        self.client.force_login(other_manager)

        response = self.client.get(
            reverse("matters:detail", kwargs={"pk": matter.pk})
        )

        self.assertEqual(response.status_code, 404)

    def test_advocate_client_access_starts_after_matter_assignment(self):
        advocate = User.objects.create_user(
            "matter-reader",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(advocate)
        detail_url = reverse(
            "clients:client-detail",
            kwargs={"pk": self.client_record.pk},
        )
        self.assertEqual(self.client.get(detail_url).status_code, 404)

        self.clear_conflict()
        matter = self.create_assessment()
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        approve_engagement(matter_id=matter.pk, actor=self.manager)
        assign_matter(matter_id=matter.pk, user_id=advocate.pk, actor=self.manager)

        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "ID / registration number")
        self.assertNotContains(response, "KRA PIN")
