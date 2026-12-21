from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models.deletion import ProtectedError

from apps.accounts.models import Role
from apps.auditlog.services import record_audit_event
from apps.matters.models import Matter, MatterStatus

from .models import ScheduleCategory, ScheduleItem, ScheduleStatus
from .selectors import schedule_items_for_user


CREATION_ROLES = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT, Role.SECRETARY)
HEARING_ACTION_ROLES = (
    Role.SUPER_ADMIN,
    Role.MANAGING_PARTNER,
    Role.ADVOCATE,
    Role.LEGAL_ASSISTANT,
)


def _get_actionable_schedule_item(*, item_id, actor):
    try:
        scoped_item_id = (
            schedule_items_for_user(actor)
            .filter(pk=item_id)
            .values_list("pk", flat=True)
            .get()
        )
    except ScheduleItem.DoesNotExist as error:
        raise PermissionDenied from error
    item = ScheduleItem.objects.select_for_update().get(pk=scoped_item_id)
    if not schedule_items_for_user(actor).filter(pk=item.pk).exists():
        raise PermissionDenied
    return item


def _get_actionable_hearing(*, item_id, actor):
    if actor.role not in HEARING_ACTION_ROLES:
        raise PermissionDenied
    item = _get_actionable_schedule_item(item_id=item_id, actor=actor)
    if item.item_type != ScheduleCategory.HEARING:
        raise PermissionDenied
    return item


def _require_category_permission(actor, item_type):
    if actor.role not in CREATION_ROLES:
        raise PermissionDenied
    if item_type in (ScheduleCategory.HEARING, ScheduleCategory.COURT_DEADLINE):
        allowed = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT)
    elif item_type == ScheduleCategory.APPOINTMENT:
        allowed = (
            Role.SUPER_ADMIN,
            Role.MANAGING_PARTNER,
            Role.ADVOCATE,
            Role.SECRETARY,
            Role.LEGAL_ASSISTANT,
        )
    else:
        allowed = CREATION_ROLES
    if actor.role not in allowed:
        raise PermissionDenied


@transaction.atomic
def create_schedule_item(
    *,
    actor,
    firm,
    item_type,
    title,
    scheduled_for,
    matter=None,
    assigned_to=None,
    location="",
    notes="",
):
    _require_category_permission(actor, item_type)
    if item_type not in ScheduleCategory.values:
        raise ValidationError("Select a valid schedule category.")
    if firm is None or (
        actor.role != Role.SUPER_ADMIN
        and (not actor.firm_id or actor.firm_id != firm.pk)
    ):
        raise PermissionDenied
    if item_type == ScheduleCategory.APPOINTMENT and not matter:
        raise ValidationError("Appointments must be linked to a client's matter.")
    if item_type == ScheduleCategory.APPOINTMENT:
        if assigned_to is None or assigned_to.role != Role.ADVOCATE:
            raise ValidationError("Select an advocate for this appointment.")
        if not assigned_to.is_active:
            raise ValidationError("The assigned advocate must be active.")
        if actor.role == Role.ADVOCATE and assigned_to.pk != actor.pk:
            raise PermissionDenied
        if not Matter.objects.for_user(assigned_to).filter(pk=matter.pk).exists():
            raise ValidationError(
                "The assigned advocate must have access to this matter."
            )
    if matter:
        if matter.firm_id != firm.pk or matter.status != MatterStatus.OPEN:
            raise ValidationError("Select an open matter in this firm.")
        if actor.role in (Role.ADVOCATE, Role.LEGAL_ASSISTANT) and not Matter.objects.for_user(
            actor
        ).filter(pk=matter.pk).exists():
            raise PermissionDenied
    if item_type in (ScheduleCategory.HEARING, ScheduleCategory.COURT_DEADLINE) and not matter:
        raise ValidationError("Select a matter for this court entry.")
    if item_type == ScheduleCategory.TASK:
        if assigned_to is None:
            raise ValidationError("Tasks must have an assignee.")
        if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER) and assigned_to.pk != actor.pk:
            raise PermissionDenied
    item = ScheduleItem(
        firm=firm,
        item_type=item_type,
        matter=matter,
        title=title.strip(),
        scheduled_for=scheduled_for,
        assigned_to=assigned_to,
        created_by=actor,
        visible_to_client=item_type == ScheduleCategory.APPOINTMENT,
        location=location.strip(),
        notes=notes.strip(),
    )
    item.full_clean()
    item.save()
    record_audit_event(
        actor=actor,
        firm=firm,
        action="schedule_item.created",
        object_type="ScheduleItem",
        object_id=item.pk,
        metadata={"category": item.item_type},
    )
    return item


@transaction.atomic
def complete_schedule_item(*, item_id, actor):
    item = _get_actionable_schedule_item(item_id=item_id, actor=actor)
    if item.item_type == ScheduleCategory.HEARING and actor.role not in HEARING_ACTION_ROLES:
        raise PermissionDenied
    if item.item_type != ScheduleCategory.HEARING and actor.role not in (
        Role.SUPER_ADMIN,
        Role.MANAGING_PARTNER,
    ) and not (
        item.created_by_id == actor.pk or item.assigned_to_id == actor.pk
    ):
        raise PermissionDenied
    if item.status != ScheduleStatus.SCHEDULED:
        raise ValidationError("Only scheduled items can be completed.")
    item.status = ScheduleStatus.COMPLETED
    item.save(update_fields=("status", "updated_at"))
    record_audit_event(
        actor=actor,
        firm=item.firm,
        action="schedule_item.completed",
        object_type="ScheduleItem",
        object_id=item.pk,
        metadata={"category": item.item_type},
    )
    return item


@transaction.atomic
def update_schedule_item(
    *,
    item_id,
    actor,
    matter,
    title,
    scheduled_for,
    location="",
    notes="",
):
    item = _get_actionable_hearing(item_id=item_id, actor=actor)
    if item.status != ScheduleStatus.SCHEDULED:
        raise ValidationError("Only scheduled hearings can be edited.")
    if (
        matter is None
        or matter.firm_id != item.firm_id
        or matter.status != MatterStatus.OPEN
    ):
        raise ValidationError("Select an open matter in this firm.")
    if actor.role in (Role.ADVOCATE, Role.LEGAL_ASSISTANT) and not Matter.objects.for_user(
        actor
    ).filter(pk=matter.pk).exists():
        raise PermissionDenied

    item.matter = matter
    item.title = title.strip()
    item.scheduled_for = scheduled_for
    item.location = location.strip()
    item.notes = notes.strip()
    item.full_clean()
    item.save(
        update_fields=(
            "matter",
            "title",
            "scheduled_for",
            "location",
            "notes",
            "updated_at",
        )
    )
    record_audit_event(
        actor=actor,
        firm=item.firm,
        action="schedule_item.updated",
        object_type="ScheduleItem",
        object_id=item.pk,
        metadata={"category": item.item_type},
    )
    return item


@transaction.atomic
def cancel_schedule_item(*, item_id, actor):
    item = _get_actionable_hearing(item_id=item_id, actor=actor)
    if item.status != ScheduleStatus.SCHEDULED:
        raise ValidationError("Only scheduled hearings can be cancelled.")
    item.status = ScheduleStatus.CANCELLED
    item.save(update_fields=("status", "updated_at"))
    record_audit_event(
        actor=actor,
        firm=item.firm,
        action="schedule_item.cancelled",
        object_type="ScheduleItem",
        object_id=item.pk,
        metadata={"category": item.item_type},
    )
    return item


@transaction.atomic
def delete_schedule_item(*, item_id, actor):
    item = _get_actionable_hearing(item_id=item_id, actor=actor)
    record_audit_event(
        actor=actor,
        firm=item.firm,
        action="schedule_item.deleted",
        object_type="ScheduleItem",
        object_id=item.pk,
        metadata={"category": item.item_type, "title": item.title},
    )
    try:
        item.delete()
    except ProtectedError as error:
        raise ValidationError(
            "This hearing has linked records and cannot be deleted. Cancel it instead."
        ) from error
