from django.db.models import Q

from apps.accounts.models import Role

from .models import ScheduleCategory, ScheduleItem


def schedule_items_for_user(user):
    queryset = ScheduleItem.objects.all()
    if not getattr(user, "is_authenticated", False):
        return queryset.none()
    if user.role == Role.SUPER_ADMIN:
        return queryset
    if not user.firm_id:
        return queryset.none()
    queryset = queryset.filter(firm_id=user.firm_id)
    if user.role in (Role.MANAGING_PARTNER, Role.SECRETARY):
        return queryset
    if user.role in (Role.ADVOCATE, Role.LEGAL_ASSISTANT):
        return queryset.filter(
            Q(assigned_to=user, item_type=ScheduleCategory.TASK)
            | Q(matter__assignments__user=user, matter__assignments__active=True)
            | Q(
                item_type=ScheduleCategory.APPOINTMENT,
                matter__responsible_advocate=user,
            )
        ).distinct()
    return queryset.none()
