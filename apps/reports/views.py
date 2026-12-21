from django.views.generic import TemplateView

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin

from .selectors import report_data


class ReportsView(RoleRequiredMixin, TemplateView):
    template_name = "reports/home.html"
    allowed_roles = (
        Role.SUPER_ADMIN,
        Role.MANAGING_PARTNER,
        Role.ADVOCATE,
        Role.LEGAL_ASSISTANT,
        Role.ACCOUNTANT,
    )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(report_data(self.request.user))
        return context
