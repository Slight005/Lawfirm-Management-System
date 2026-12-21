from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from django.views.generic import ListView

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin, role_required

from .selectors import notifications_for_user
from .services import mark_notification_read


NOTIFICATION_ROLES = (
    Role.SUPER_ADMIN,
    Role.MANAGING_PARTNER,
    Role.ADVOCATE,
    Role.LEGAL_ASSISTANT,
)


class NotificationListView(RoleRequiredMixin, ListView):
    template_name = "notifications/list.html"
    context_object_name = "notifications"
    paginate_by = 50
    allowed_roles = NOTIFICATION_ROLES

    def get_queryset(self):
        return notifications_for_user(self.request.user).select_related(
            "schedule_item", "schedule_item__matter"
        )


@role_required(*NOTIFICATION_ROLES)
@require_POST
def mark_read(request, pk):
    get_object_or_404(notifications_for_user(request.user), pk=pk)
    notification = mark_notification_read(notification_id=pk, user=request.user)
    if notification.read_at:
        messages.success(request, "Notification marked as read.")
    return redirect("notifications:list")
