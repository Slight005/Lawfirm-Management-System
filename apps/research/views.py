from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.views.generic import FormView, ListView

from apps.accounts.permissions import RoleRequiredMixin

from .forms import ResearchEntryForm
from .selectors import RESEARCH_ROLES, research_for_user
from .services import get_ai_adapter


class ResearchListView(RoleRequiredMixin, ListView):
    template_name = "research/list.html"
    context_object_name = "entries"
    paginate_by = 25
    allowed_roles = RESEARCH_ROLES

    def get_queryset(self):
        self.search_query = self.request.GET.get("q", "")
        return research_for_user(self.request.user, self.search_query)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.search_query
        context["ai_available"] = get_ai_adapter().available
        return context


class ResearchCreateView(RoleRequiredMixin, FormView):
    template_name = "research/form.html"
    form_class = ResearchEntryForm
    allowed_roles = RESEARCH_ROLES

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        try:
            form.save()
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, "Research entry saved.")
        return redirect("research:list")
