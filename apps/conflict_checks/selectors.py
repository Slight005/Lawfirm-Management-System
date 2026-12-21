from apps.accounts.models import Role

from .models import ConflictCheck


def conflict_checks_for_user(user):
    queryset = ConflictCheck.objects.all()
    if not getattr(user, "is_authenticated", False):
        return queryset.none()
    if user.role == Role.SUPER_ADMIN:
        return queryset
    if user.role not in (Role.MANAGING_PARTNER, Role.LEGAL_ASSISTANT) or not user.firm_id:
        return queryset.none()
    return queryset.filter(firm_id=user.firm_id)
