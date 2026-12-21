from django.db import transaction

from .models import AuditLog


@transaction.atomic
def record_audit_event(*, actor, firm, action, object_type, object_id, metadata=None):
    if not getattr(actor, "is_authenticated", False) or firm is None:
        raise ValueError("Audit events require an authenticated actor and firm.")
    event = AuditLog(
        firm=firm,
        actor=actor,
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        metadata=metadata or {},
    )
    event.save()
    return event
