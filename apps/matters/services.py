from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.auditlog.services import record_audit_event
from apps.clients.services import next_reference_code
from apps.conflict_checks.models import ConflictStatus

from .models import Matter, MatterAssignment, MatterStatus


CREATE_ROLES = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER)


def _require_firm_access(user, firm):
    if firm is None or (
        user.role != Role.SUPER_ADMIN
        and (not user.firm_id or user.firm_id != firm.pk)
    ):
        raise PermissionDenied


@transaction.atomic
def create_matter_assessment(*, firm, client, title, created_by, conflict_check=None, **fields):
    if created_by.role not in CREATE_ROLES:
        raise PermissionDenied
    _require_firm_access(created_by, firm)
    if client.firm_id != firm.pk:
        raise ValidationError("The client must belong to this firm.")
    if not conflict_check:
        raise ValidationError("A conflict check is required before matter assessment.")
    if conflict_check.firm_id != firm.pk:
        raise ValidationError("The conflict check must belong to this firm.")
    if conflict_check.status != ConflictStatus.CLEAR:
        raise ValidationError("The conflict check must be cleared before matter assessment.")
    matter = Matter(
        firm=firm,
        client=client,
        title=title.strip(),
        conflict_check=conflict_check,
        created_by=created_by,
        status=MatterStatus.ASSESSMENT,
        reference_code=next_reference_code("MT"),
        **fields,
    )
    matter.full_clean()
    matter.save()
    record_audit_event(
        actor=created_by,
        firm=firm,
        action="matter.assessment_created",
        object_type="Matter",
        object_id=matter.pk,
        metadata={"reference": matter.reference_code},
    )
    return matter


@transaction.atomic
def submit_matter_for_approval(*, matter_id, actor):
    if actor.role not in CREATE_ROLES:
        raise PermissionDenied
    matter = Matter.objects.for_user(actor).select_for_update().get(pk=matter_id)
    if matter.status != MatterStatus.ASSESSMENT:
        raise ValidationError("Only matters under assessment can be submitted.")
    if not matter.conflict_check or matter.conflict_check.status != ConflictStatus.CLEAR:
        raise ValidationError("A Managing Partner must clear the conflict check first.")
    matter.status = MatterStatus.PENDING_APPROVAL
    matter.save(update_fields=("status", "updated_at"))
    record_audit_event(
        actor=actor,
        firm=matter.firm,
        action="matter.submitted_for_approval",
        object_type="Matter",
        object_id=matter.pk,
        metadata={"status": matter.status},
    )
    return matter


@transaction.atomic
def approve_engagement(*, matter_id, actor):
    if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
        raise PermissionDenied
    matter = Matter.objects.for_user(actor).select_for_update().get(pk=matter_id)
    if matter.status != MatterStatus.PENDING_APPROVAL:
        raise ValidationError("The matter is not awaiting engagement approval.")
    if not matter.conflict_check or matter.conflict_check.status != ConflictStatus.CLEAR:
        raise ValidationError("A clear conflict check is required before opening a matter.")
    matter.status = MatterStatus.OPEN
    matter.engagement_approved_by = actor
    matter.engagement_approved_at = timezone.now()
    matter.opened_at = matter.engagement_approved_at
    matter.full_clean()
    matter.save(
        update_fields=(
            "status",
            "engagement_approved_by",
            "engagement_approved_at",
            "opened_at",
            "updated_at",
        )
    )
    record_audit_event(
        actor=actor,
        firm=matter.firm,
        action="matter.engagement_approved",
        object_type="Matter",
        object_id=matter.pk,
        metadata={"status": matter.status},
    )
    return matter


@transaction.atomic
def assign_matter(*, matter_id, user_id, actor, assignment_role=""):
    if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
        raise PermissionDenied
    matter = Matter.objects.for_user(actor).select_for_update().get(pk=matter_id)
    if matter.status != MatterStatus.OPEN:
        raise ValidationError("Only open matters can be assigned.")
    assignee = User.objects.get(pk=user_id)
    _require_firm_access(actor, matter.firm)
    assignment, _ = MatterAssignment.objects.get_or_create(
        matter=matter,
        user=assignee,
        defaults={
            "assigned_by": actor,
            "assignment_role": assignment_role.strip(),
            "active": True,
        },
    )
    if assignment.assigned_by_id != actor.pk or not assignment.active:
        assignment.assigned_by = actor
        assignment.assignment_role = assignment_role.strip()
        assignment.active = True
    assignment.full_clean()
    assignment.save()
    record_audit_event(
        actor=actor,
        firm=matter.firm,
        action="matter.assigned",
        object_type="MatterAssignment",
        object_id=assignment.pk,
        metadata={"matter_reference": matter.reference_code},
    )
    return assignment


@transaction.atomic
def close_matter(*, matter_id, actor, reason):
    if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
        raise PermissionDenied
    matter = Matter.objects.for_user(actor).select_for_update().get(pk=matter_id)
    if matter.status not in (MatterStatus.OPEN, MatterStatus.RESOLVED):
        raise ValidationError("Only open or resolved matters can be closed.")
    if not reason.strip():
        raise ValidationError({"reason": "A closure reason is required."})
    matter.status = MatterStatus.CLOSED
    matter.closed_by = actor
    matter.closed_at = timezone.now()
    matter.closure_reason = reason.strip()
    matter.full_clean()
    matter.save(
        update_fields=("status", "closed_by", "closed_at", "closure_reason", "updated_at")
    )
    record_audit_event(
        actor=actor,
        firm=matter.firm,
        action="matter.closed",
        object_type="Matter",
        object_id=matter.pk,
        metadata={"status": matter.status},
    )
    return matter
