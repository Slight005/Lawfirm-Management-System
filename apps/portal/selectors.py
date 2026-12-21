from apps.accounts.models import Role
from apps.matters.models import Matter

from .models import MatterMessage, MessageVisibility


def matters_for_messaging(user):
    if not getattr(user, "is_authenticated", False):
        return Matter.objects.none()
    if user.role == Role.CLIENT:
        return Matter.objects.filter(client__portal_user=user)
    return Matter.objects.for_user(user)


def messages_for_user(user):
    queryset = MatterMessage.objects.all()
    if not getattr(user, "is_authenticated", False):
        return queryset.none()
    if user.role == Role.CLIENT:
        return queryset.filter(
            matter__client__portal_user=user,
            visibility=MessageVisibility.CLIENT_VISIBLE,
        )
    matters = matters_for_messaging(user)
    if user.role in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
        return queryset.filter(matter__in=matters)
    if user.role in (Role.ADVOCATE, Role.LEGAL_ASSISTANT):
        return queryset.filter(matter__in=matters)
    return queryset.none()


def unread_messages_for_user(user):
    return (
        messages_for_user(user)
        .exclude(sender=user)
        .exclude(read_receipts__reader=user)
    )
