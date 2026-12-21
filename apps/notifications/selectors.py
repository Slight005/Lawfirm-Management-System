from apps.accounts.models import Role

from .models import Notification


def notifications_for_user(user):
    queryset = Notification.objects.all()
    if not getattr(user, "is_authenticated", False):
        return queryset.none()
    if user.role not in (
        Role.SUPER_ADMIN,
        Role.MANAGING_PARTNER,
        Role.ADVOCATE,
        Role.LEGAL_ASSISTANT,
    ):
        return queryset.none()
    return queryset.filter(recipient=user)
