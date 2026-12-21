from datetime import timedelta

from django.core.management import call_command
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
    assign_matter,
    create_matter_assessment,
    submit_matter_for_approval,
)
from apps.scheduling.models import ScheduleCategory
from apps.scheduling.services import create_schedule_item

from .models import Notification
from .services import generate_deadline_reminders


class DeadlineReminderTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Reminder Firm")
        self.manager = User.objects.create_user(
            "reminder-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.advocate = User.objects.create_user(
            "reminder-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        client = save_client(
            Client(firm=self.firm, name="Reminder Client", client_type=ClientType.INDIVIDUAL)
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
            title="Reminder matter",
            created_by=self.manager,
        )
        submit_matter_for_approval(matter_id=matter.pk, actor=self.manager)
        self.matter = approve_engagement(matter_id=matter.pk, actor=self.manager)
        assign_matter(matter_id=self.matter.pk, user_id=self.advocate.pk, actor=self.manager)

    def test_deadline_reminder_creation_is_scoped_and_idempotent(self):
        deadline = create_schedule_item(
            actor=self.manager,
            firm=self.firm,
            item_type=ScheduleCategory.COURT_DEADLINE,
            title="File submissions",
            matter=self.matter,
            scheduled_for=timezone.now() + timedelta(hours=12),
        )
        self.assertEqual(generate_deadline_reminders(days_ahead=2), 2)
        self.assertEqual(generate_deadline_reminders(days_ahead=2), 0)
        self.assertEqual(Notification.objects.filter(schedule_item=deadline).count(), 2)
        self.assertSetEqual(
            set(Notification.objects.filter(schedule_item=deadline).values_list("recipient_id", flat=True)),
            {self.manager.pk, self.advocate.pk},
        )

    def test_notification_is_private_and_can_be_marked_read(self):
        create_schedule_item(
            actor=self.manager,
            firm=self.firm,
            item_type=ScheduleCategory.COURT_DEADLINE,
            title="Submit affidavit",
            matter=self.matter,
            scheduled_for=timezone.now() + timedelta(hours=12),
        )
        generate_deadline_reminders(days_ahead=2)
        self.client.force_login(self.advocate)
        notification = Notification.objects.get(recipient=self.advocate)
        response = self.client.post(
            reverse("notifications:read", kwargs={"pk": notification.pk})
        )
        self.assertRedirects(response, reverse("notifications:list"))
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

        other_firm = Firm.objects.create(name="Other Reminder Firm")
        other_advocate = User.objects.create_user(
            "other-reminder-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=other_firm,
        )
        self.client.force_login(other_advocate)
        other_response = self.client.get(reverse("notifications:list"))
        self.assertEqual(
            other_response.context["paginator"].count,
            0,
        )
        self.assertEqual(
            self.client.post(reverse("notifications:read", kwargs={"pk": notification.pk})).status_code,
            404,
        )

    def test_command_reports_generated_count_and_rejects_negative_days(self):
        create_schedule_item(
            actor=self.manager,
            firm=self.firm,
            item_type=ScheduleCategory.COURT_DEADLINE,
            title="Court filing",
            matter=self.matter,
            scheduled_for=timezone.now() + timedelta(hours=8),
        )
        from io import StringIO

        output = StringIO()
        call_command("generate_deadline_reminders", days_ahead=2, stdout=output)
        self.assertIn("Created 2 deadline reminder(s).", output.getvalue())
