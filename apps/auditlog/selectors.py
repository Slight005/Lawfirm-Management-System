from apps.accounts.models import Role

from .models import AuditLog


def audit_logs_for_user(user):
    queryset = AuditLog.objects.all()
    if not getattr(user, "is_authenticated", False):
        return queryset.none()
    if user.role == Role.SUPER_ADMIN:
        return queryset
    if user.role == Role.MANAGING_PARTNER and user.firm_id:
        return queryset.filter(firm_id=user.firm_id)
    return queryset.none()
