from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.clients.models import Client, ClientType
from apps.clients.services import save_client
from apps.conflict_checks.models import ConflictStatus
from apps.conflict_checks.services import create_conflict_check, review_conflict_check
from apps.firms.models import Firm
from apps.matters.services import (
    approve_engagement,
    create_matter_assessment,
    assign_matter,
    submit_matter_for_approval,
)

from .forms import ScheduleItemForm
from .models import ScheduleCategory, ScheduleItem, ScheduleStatus
from .selectors import schedule_items_for_user
from .services import complete_schedule_item, create_schedule_item


class SchedulingTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Scheduling Firm")
        self.manager = User.objects.create_user(
            "schedule-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.advocate = User.objects.create_user(
            "schedule-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        client = save_client(
            Client(firm=self.firm, name="Schedule Client", client_type=ClientType.INDIVIDUAL)
        )
        check = create_conflict_check(
            firm=self.firm,
            subject_name=client.name,
            actor=self.manager,
            client=client,
        )
        check = review_conflict_check(
            check_id=check.pk,
            actor=self.manager,
            decision=ConflictStatus.CLEAR,
        )
        matter = create_matter_assessment(
            firm=self.firm,
            client=client,
            conflict_check=check,
            title="Schedule matter",
            created_by=self.manager,
        )
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        self.matter = approve_engagement(matter_id=matter.pk, actor=self.manager)
        assign_matter(
            matter_id=self.matter.pk,
            user_id=self.advocate.pk,
            actor=self.manager,
        )

    def create_item(self, *, category=ScheduleCategory.TASK, assigned_to=None, matter=None):
        return create_schedule_item(
            actor=self.manager,
            firm=self.firm,
            item_type=category,
            title="Prepare court bundle",
            scheduled_for=timezone.now() + timedelta(days=2),
            matter=matter,
            assigned_to=assigned_to,
            location="Nairobi",
        )

    def test_hearing_and_deadline_require_open_matter(self):
        item = self.create_item(
            category=ScheduleCategory.HEARING,
            matter=self.matter,
        )
        self.assertEqual(item.firm_id, self.firm.pk)
        with self.assertRaises(ValidationError):
            create_schedule_item(
                actor=self.manager,
                firm=self.firm,
                item_type=ScheduleCategory.COURT_DEADLINE,
                title="File response",
                scheduled_for=timezone.now() + timedelta(days=1),
            )

    def test_task_requires_assignee_and_assignment_scope(self):
        with self.assertRaises(ValidationError):
            create_schedule_item(
                actor=self.manager,
                firm=self.firm,
                item_type=ScheduleCategory.TASK,
                title="Unassigned",
                scheduled_for=timezone.now(),
            )
        task = self.create_item(assigned_to=self.advocate, matter=self.matter)
        self.assertTrue(schedule_items_for_user(self.advocate).filter(pk=task.pk).exists())
        self.assertEqual(complete_schedule_item(item_id=task.pk, actor=self.advocate).status, ScheduleStatus.COMPLETED)

    def test_task_form_requires_assignee(self):
        form = ScheduleItemForm(
            data={
                "title": "Task without an assignee",
                "scheduled_for": (timezone.now() + timedelta(days=1)).strftime(
                    "%Y-%m-%dT%H:%M"
                ),
            },
            user=self.manager,
            item_type=ScheduleCategory.TASK,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("assigned_to", form.errors)

    def test_advocate_can_create_appointment_visible_to_matter_client(self):
        portal_user = User.objects.create_user(
            "schedule-portal-client",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=self.firm,
        )
        client = self.matter.client
        client.portal_user = portal_user
        client.save(update_fields=("portal_user", "updated_at"))
        appointment_url = reverse(
            "scheduling:create",
            kwargs={"item_type": ScheduleCategory.APPOINTMENT},
        )
        scheduled_for = (timezone.now() + timedelta(days=2)).strftime(
            "%Y-%m-%dT%H:%M"
        )
        self.client.force_login(self.advocate)

        form_response = self.client.get(appointment_url)
        self.assertEqual(form_response.status_code, 200)
        self.assertContains(form_response, "Client / matter")
        self.assertContains(
            form_response,
            f"{client.name} - {self.matter.reference_code}: {self.matter.title}",
        )
        missing_matter_response = self.client.post(
            appointment_url,
            {
                "title": "Client consultation",
                "scheduled_for": scheduled_for,
                "location": "Firm office",
            },
        )
        self.assertEqual(missing_matter_response.status_code, 200)
        self.assertIn("matter", missing_matter_response.context["form"].errors)

        response = self.client.post(
            appointment_url,
            {
                "matter": str(self.matter.pk),
                "title": "Client consultation",
                "scheduled_for": scheduled_for,
                "location": "Firm office",
                "notes": "Bring the signed documents.",
                "assigned_to": str(self.advocate.pk),
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "scheduling:list",
                kwargs={"item_type": ScheduleCategory.APPOINTMENT},
            ),
        )
        appointment = ScheduleItem.objects.get(title="Client consultation")
        self.assertTrue(appointment.visible_to_client)
        self.assertEqual(appointment.assigned_to, self.advocate)
        self.assertTrue(
            schedule_items_for_user(self.advocate).filter(pk=appointment.pk).exists()
        )
        staff_response = self.client.get(
            reverse(
                "scheduling:list",
                kwargs={"item_type": ScheduleCategory.APPOINTMENT},
            )
        )
        self.assertContains(staff_response, "Firm office")
        self.assertContains(staff_response, "Bring the signed documents.")
        self.assertContains(staff_response, "schedule-advocate")

        self.client.force_login(portal_user)
        portal_response = self.client.get(reverse("portal:home"))
        self.assertContains(portal_response, "Client consultation")
        self.assertContains(portal_response, "Firm office")
        self.assertContains(portal_response, "With:")
        self.assertContains(portal_response, "schedule-advocate")
        self.assertContains(portal_response, "Bring the signed documents.")

    def test_appointment_requires_a_client_matter(self):
        with self.assertRaises(ValidationError):
            create_schedule_item(
                actor=self.manager,
                firm=self.firm,
                item_type=ScheduleCategory.APPOINTMENT,
                title="Unlinked appointment",
                scheduled_for=timezone.now() + timedelta(days=1),
            )

    def test_cross_firm_matter_and_assignee_are_rejected(self):
        other_firm = Firm.objects.create(name="Other Scheduling Firm")
        other_user = User.objects.create_user(
            "other-schedule-user",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=other_firm,
        )
        with self.assertRaises(ValidationError):
            self.create_item(assigned_to=other_user, matter=self.matter)
        invalid = ScheduleItem(
            firm=self.firm,
            item_type=ScheduleCategory.APPOINTMENT,
            matter=self.matter,
            title="Invalid cross-firm assignee",
            scheduled_for=timezone.now(),
            assigned_to=other_user,
            created_by=self.manager,
        )
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_secretary_cannot_create_hearing(self):
        secretary = User.objects.create_user(
            "schedule-secretary",
            password="Str0ng-pass!",
            role=Role.SECRETARY,
            firm=self.firm,
        )
        with self.assertRaises(PermissionDenied):
            create_schedule_item(
                actor=secretary,
                firm=self.firm,
                item_type=ScheduleCategory.HEARING,
                title="Restricted",
                scheduled_for=timezone.now(),
                matter=self.matter,
            )

    def test_schedule_pages_and_role_protection(self):
        self.create_item(category=ScheduleCategory.HEARING, matter=self.matter)
        self.client.force_login(self.advocate)
        response = self.client.get(
            reverse("scheduling:list", kwargs={"item_type": ScheduleCategory.HEARING})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Prepare court bundle")
        self.client.force_login(
            User.objects.create_user(
                "schedule-client",
                password="Str0ng-pass!",
                role=Role.CLIENT,
                firm=self.firm,
            )
        )
        self.assertEqual(
            self.client.get(
                reverse("scheduling:list", kwargs={"item_type": ScheduleCategory.HEARING})
            ).status_code,
            403,
        )

    def test_hearing_row_shows_action_buttons(self):
        self.create_item(category=ScheduleCategory.HEARING, matter=self.matter)
        self.client.force_login(self.advocate)

        response = self.client.get(
            reverse("scheduling:list", kwargs={"item_type": ScheduleCategory.HEARING})
        )

        self.assertEqual(response.status_code, 200)
        for action in ("Edit", "Complete", "Cancel", "Delete"):
            self.assertContains(response, action)

    def test_advocate_can_edit_hearing(self):
        hearing = self.create_item(
            category=ScheduleCategory.HEARING,
            matter=self.matter,
        )
        self.client.force_login(self.advocate)
        edit_url = reverse("scheduling:hearing-update", kwargs={"pk": hearing.pk})

        response = self.client.get(edit_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Edit hearing")

        response = self.client.post(
            edit_url,
            {
                "matter": self.matter.pk,
                "title": "Updated hearing",
                "scheduled_for": (timezone.now() + timedelta(days=4)).strftime(
                    "%Y-%m-%dT%H:%M"
                ),
                "location": "Courtroom 2",
                "notes": "Bring the original documents.",
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "scheduling:list",
                kwargs={"item_type": ScheduleCategory.HEARING},
            ),
        )
        hearing.refresh_from_db()
        self.assertEqual(hearing.title, "Updated hearing")
        self.assertEqual(hearing.location, "Courtroom 2")

    def test_advocate_can_complete_cancel_and_delete_hearings(self):
        completed = self.create_item(
            category=ScheduleCategory.HEARING,
            matter=self.matter,
        )
        cancelled = self.create_item(
            category=ScheduleCategory.HEARING,
            matter=self.matter,
        )
        deleted = self.create_item(
            category=ScheduleCategory.HEARING,
            matter=self.matter,
        )
        self.client.force_login(self.advocate)

        response = self.client.post(
            reverse("scheduling:complete", kwargs={"pk": completed.pk})
        )
        self.assertEqual(response.status_code, 302)
        completed.refresh_from_db()
        self.assertEqual(completed.status, ScheduleStatus.COMPLETED)

        response = self.client.post(
            reverse("scheduling:hearing-cancel", kwargs={"pk": cancelled.pk})
        )
        self.assertEqual(response.status_code, 302)
        cancelled.refresh_from_db()
        self.assertEqual(cancelled.status, ScheduleStatus.CANCELLED)

        delete_url = reverse("scheduling:hearing-delete", kwargs={"pk": deleted.pk})
        self.assertEqual(self.client.get(delete_url).status_code, 200)
        response = self.client.post(delete_url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ScheduleItem.objects.filter(pk=deleted.pk).exists())
        response = self.client.post(delete_url)
        self.assertEqual(response.status_code, 302)
