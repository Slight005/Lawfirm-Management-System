from apps.accounts.models import Role

from .models import Expense, Invoice


def _firm_scoped(queryset, user):
    if not getattr(user, "is_authenticated", False):
        return queryset.none()
    if user.role == Role.SUPER_ADMIN:
        return queryset
    if user.role not in (Role.MANAGING_PARTNER, Role.ACCOUNTANT) or not user.firm_id:
        return queryset.none()
    return queryset.filter(firm_id=user.firm_id)


def invoices_for_user(user):
    if getattr(user, "is_authenticated", False) and user.role == Role.CLIENT:
        return Invoice.objects.filter(client__portal_user=user)
    return _firm_scoped(Invoice.objects.all(), user)


def expenses_for_user(user):
    return _firm_scoped(Expense.objects.all(), user)
