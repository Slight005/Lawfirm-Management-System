from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.scheduling.models import ScheduleCategory, ScheduleItem, ScheduleStatus

from .models import Notification, NotificationKind


@transaction.atomic
def generate_deadline_reminders(*, days_ahead=1, today=None):
    if days_ahead < 0:
        raise ValueError("days_ahead must be zero or greater.")
    today = today or timezone.localdate()
    last_day = today + timedelta(days=days_ahead)
    deadlines = ScheduleItem.objects.filter(
        item_type=ScheduleCategory.COURT_DEADLINE,
        status=ScheduleStatus.SCHEDULED,
        scheduled_for__date__range=(today, last_day),
    ).select_related("firm", "matter")
    created = 0
    for deadline in deadlines:
        recipients = set(
            deadline.matter.assignments.filter(active=True).values_list(
                "user_id", flat=True
            )
        )
        recipients.update(
            User.objects.filter(
                firm_id=deadline.firm_id,
                role=Role.MANAGING_PARTNER,
                is_active=True,
            ).values_list("pk", flat=True)
        )
        for recipient_id in recipients:
            _created_notification, was_created = Notification.objects.get_or_create(
                recipient_id=recipient_id,
                schedule_item=deadline,
                kind=NotificationKind.DEADLINE_REMINDER,
                defaults={
                    "firm": deadline.firm,
                    "title": f"Court deadline: {deadline.title}",
                    "body": (
                        f"{deadline.matter.reference_code} is due "
                        f"{timezone.localtime(deadline.scheduled_for).strftime('%d %b %Y, %H:%M')}."
                    ),
                },
            )
            created += int(was_created)
    return created


@transaction.atomic
def mark_notification_read(*, notification_id, user):
    notification = Notification.objects.select_for_update().get(
        pk=notification_id,
        recipient=user,
    )
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=("read_at", "updated_at"))
    return notification
