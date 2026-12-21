from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from difflib import SequenceMatcher
import re
import unicodedata

from apps.accounts.models import Role
from apps.auditlog.services import record_audit_event
from apps.clients.models import Client

from .models import ConflictCheck, ConflictStatus
from .selectors import conflict_checks_for_user


def normalize_conflict_name(value):
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(char for char in value if char.isalnum() or char.isspace())
    words = sorted(re.sub(r"\s+", " ", value.lower()).strip().split())
    return " ".join(words)


def normalize_phone(value):
    return re.sub(r"\D", "", value or "")


def run_firm_conflict_check(*, firm, name, phone="", email="", other_parties="", actor, client=None):
    matches = []
    normalized_name = normalize_conflict_name(name)
    normalized_phone = normalize_phone(phone)
    normalized_email = (email or "").strip().lower()
    party_names = [part.strip() for part in re.split(r"[,\n;]", other_parties or "") if part.strip()]

    existing_clients = Client.objects.filter(firm=firm)
    if client is not None:
        existing_clients = existing_clients.exclude(pk=client.pk)
    for existing in existing_clients.iterator():
        signals = []
        existing_name = normalize_conflict_name(existing.name)
        if normalized_name and existing_name:
            similarity = SequenceMatcher(None, normalized_name, existing_name).ratio()
            if normalized_name == existing_name or similarity >= 0.88:
                signals.append("name")
        if normalized_phone and normalize_phone(existing.phone) == normalized_phone:
            signals.append("phone")
        if normalized_email and (existing.email or "").strip().lower() == normalized_email:
            signals.append("email")
        for party_name in party_names:
            if SequenceMatcher(
                None,
                normalize_conflict_name(party_name),
                existing_name,
            ).ratio() >= 0.88:
                signals.append("other_party")
        if signals:
            matches.append({
                "type": "client",
                "reference": existing.reference_code,
                "name": existing.name,
                "signals": sorted(set(signals)),
            })

    for matter in __import__("apps.matters.models", fromlist=["Matter"]).Matter.objects.filter(firm=firm).iterator():
        recorded = [matter.title]
        recorded.extend([part.strip() for part in re.split(r"[,\n;]", matter.other_parties or "") if part.strip()])
        for party_name in recorded:
            existing_name = normalize_conflict_name(party_name)
            if normalized_name and existing_name:
                similarity = SequenceMatcher(None, normalized_name, existing_name).ratio()
                if similarity >= 0.88:
                    matches.append({
                        "type": "matter_party",
                        "reference": matter.reference_code,
                        "name": party_name,
                        "signals": ["name"],
                    })

    status = ConflictStatus.CLEAR if not matches else ConflictStatus.PENDING_REVIEW
    check = ConflictCheck.objects.create(
        firm=firm,
        subject_name=name.strip(),
        client=client,
        potential_matches=matches,
        status=status,
        created_by=actor,
    )
    record_audit_event(
        actor=actor,
        firm=firm,
        action="conflict_check.run",
        object_type="ConflictCheck",
        object_id=check.pk,
        metadata={"status": status, "match_count": len(matches)},
    )
    for match in matches:
        record_audit_event(
            actor=actor,
            firm=firm,
            action="conflict_check.match",
            object_type="ConflictCheck",
            object_id=check.pk,
            metadata=match,
        )
    return check


@transaction.atomic
def create_conflict_check(*, firm, subject_name, actor, client=None, prospective_client=None):
    if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.LEGAL_ASSISTANT, Role.ADVOCATE):
        raise PermissionDenied
    if firm is None:
        raise PermissionDenied
    if actor.role != Role.SUPER_ADMIN and actor.firm_id != firm.pk:
        raise PermissionDenied
    if client and client.firm_id != firm.pk:
        raise ValidationError("The client must belong to this firm.")
    if prospective_client and prospective_client.firm_id != firm.pk:
        raise ValidationError("The prospective client must belong to this firm.")

    matches = Client.objects.filter(firm=firm, name__icontains=subject_name).values(
        "reference_code",
        "name",
    )
    match_snapshot = list(matches[:50])
    check = ConflictCheck.objects.create(
        firm=firm,
        subject_name=subject_name.strip(),
        client=client,
        prospective_client=prospective_client,
        potential_matches=match_snapshot,
        status=ConflictStatus.PENDING_REVIEW,
        created_by=actor,
    )
    record_audit_event(
        actor=actor,
        firm=firm,
        action="conflict_check.created",
        object_type="ConflictCheck",
        object_id=check.pk,
        metadata={"status": check.status},
    )
    return check


@transaction.atomic
def review_conflict_check(*, check_id, actor, decision, notes=""):
    if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
        raise PermissionDenied
    if decision not in (ConflictStatus.CLEAR, ConflictStatus.CONFLICT_CONFIRMED):
        raise ValidationError("Choose a valid conflict decision.")
    check = (
        conflict_checks_for_user(actor)
        .select_for_update()
        .get(pk=check_id)
    )
    if check.status != ConflictStatus.PENDING_REVIEW:
        raise ValidationError("This conflict check has already been reviewed.")
    check.status = decision
    check.reviewed_by = actor
    check.reviewed_at = timezone.now()
    check.review_notes = notes.strip()
    check.save(
        update_fields=("status", "reviewed_by", "reviewed_at", "review_notes", "updated_at")
    )
    record_audit_event(
        actor=actor,
        firm=check.firm,
        action="conflict_check.reviewed",
        object_type="ConflictCheck",
        object_id=check.pk,
        metadata={"decision": decision},
    )
    from apps.matters.models import Matter, MatterStatus, MatterAssignment
    for matter in Matter.objects.filter(conflict_check=check):
        if decision == ConflictStatus.CLEAR:
            matter.status = MatterStatus.OPEN
            matter.opened_at = timezone.now()
            matter.full_clean()
            matter.save(update_fields=("status", "opened_at", "updated_at"))
            if matter.responsible_advocate_id:
                MatterAssignment.objects.get_or_create(
                    matter=matter,
                    user=matter.responsible_advocate,
                    defaults={
                        "assigned_by": actor,
                        "assignment_role": "Responsible advocate",
                        "active": True,
                    },
                )
        else:
            matter.status = MatterStatus.ON_HOLD
            matter.save(update_fields=("status", "updated_at"))
    return check
