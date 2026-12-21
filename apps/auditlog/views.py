from django.views.generic import ListView

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin

from .selectors import audit_logs_for_user


class AuditLogListView(RoleRequiredMixin, ListView):
    template_name = "auditlog/list.html"
    context_object_name = "audit_events"
    paginate_by = 50
    allowed_roles = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER)

    def get_queryset(self):
        return audit_logs_for_user(self.request.user).select_related("actor", "firm")
