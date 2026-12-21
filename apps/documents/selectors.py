from apps.accounts.models import Role
from apps.matters.models import Matter

from .models import Document, DocumentVisibility


def documents_for_user(user):
    queryset = Document.objects.all()
    if not getattr(user, "is_authenticated", False):
        return queryset.none()
    if user.role == Role.SUPER_ADMIN:
        return queryset
    if not user.firm_id:
        return queryset.none()
    queryset = queryset.filter(firm_id=user.firm_id)
    if user.role in (Role.MANAGING_PARTNER,):
        return queryset
    if user.role in (Role.ADVOCATE, Role.LEGAL_ASSISTANT):
        matter_ids = Matter.objects.for_user(user).values("pk")
        return queryset.filter(matter_id__in=matter_ids)
    if user.role == Role.CLIENT:
        return queryset.filter(
            visibility=DocumentVisibility.CLIENT_VISIBLE,
            matter__client__portal_user=user,
        )
    return queryset.none()
