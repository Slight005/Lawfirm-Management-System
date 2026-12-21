from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.accounts.models import Role
from apps.auditlog.services import record_audit_event

from .models import MatterMessage, MatterMessageRead, MessageVisibility
from .selectors import (
    matters_for_messaging,
    messages_for_user,
    unread_messages_for_user,
)


MESSAGE_ROLES = (
    Role.SUPER_ADMIN,
    Role.MANAGING_PARTNER,
    Role.ADVOCATE,
    Role.LEGAL_ASSISTANT,
    Role.CLIENT,
)


@transaction.atomic
def create_message(
    *,
    actor,
    matter,
    body,
    visibility=MessageVisibility.CLIENT_VISIBLE,
    reply_to=None,
):
    if actor.role not in MESSAGE_ROLES:
        raise PermissionDenied
    if not matters_for_messaging(actor).filter(pk=matter.pk).exists():
        raise PermissionDenied
    if actor.role == Role.CLIENT:
        visibility = MessageVisibility.CLIENT_VISIBLE
    if reply_to:
        if (
            reply_to.matter_id != matter.pk
            or reply_to.visibility != MessageVisibility.CLIENT_VISIBLE
            or not messages_for_user(actor).filter(
                pk=reply_to.pk,
                matter=matter,
                visibility=MessageVisibility.CLIENT_VISIBLE,
            ).exists()
        ):
            raise PermissionDenied
        reply_to = reply_to.reply_to or reply_to
        visibility = reply_to.visibility
    message = MatterMessage(
        firm=matter.firm,
        matter=matter,
        sender=actor,
        reply_to=reply_to,
        body=body.strip(),
        visibility=visibility,
    )
    message.full_clean()
    message.save()
    record_audit_event(
        actor=actor,
        firm=matter.firm,
        action="matter_message.created",
        object_type="MatterMessage",
        object_id=message.pk,
        metadata={
            "matter_reference": matter.reference_code,
            "visibility": message.visibility,
            "reply_to": str(reply_to.pk) if reply_to else None,
        },
    )
    return message


def mark_messages_read(*, reader, messages):
    message_ids = [message.pk for message in messages]
    if not message_ids:
        return

    unread_ids = unread_messages_for_user(reader).filter(
        pk__in=message_ids
    ).values_list("pk", flat=True)
    MatterMessageRead.objects.bulk_create(
        [
            MatterMessageRead(message_id=message_id, reader=reader)
            for message_id in unread_ids
        ],
        ignore_conflicts=True,
    )
