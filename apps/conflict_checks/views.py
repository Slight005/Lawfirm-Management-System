from uuid import UUID

from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import ValidationError
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.cache import never_cache
from django.views.generic import CreateView, DetailView, ListView

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin, role_required
from apps.clients.selectors import clients_for_user, prospective_clients_for_user
from apps.firms.models import Firm

from .models import ConflictCheck
from .selectors import conflict_checks_for_user
from .forms import ConflictCheckForm, ConflictReviewForm
from .services import review_conflict_check


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.LEGAL_ASSISTANT)
@require_GET
@never_cache
def options(request):
    if request.user.role == Role.SUPER_ADMIN:
        try:
            firm_id = UUID(request.GET.get("firm", ""))
        except (TypeError, ValueError, AttributeError):
            return HttpResponseBadRequest("Select a valid firm.")
        firm = get_object_or_404(Firm, pk=firm_id)
    else:
        firm = request.user.firm
        if firm is None:
            return HttpResponseForbidden("Your account is not assigned to a firm.")
        requested_firm = request.GET.get("firm")
        if requested_firm and requested_firm != str(firm.pk):
            return HttpResponseForbidden("You cannot access another firm's records.")

    clients = clients_for_user(request.user).filter(firm=firm).order_by(
        "name", "reference_code"
    )
    prospective_clients = prospective_clients_for_user(request.user).filter(
        firm=firm
    ).order_by("name", "reference_code")
    return JsonResponse(
        {
            "clients": [
                {"id": str(client.pk), "label": str(client)}
                for client in clients
            ],
            "prospective_clients": [
                {"id": str(lead.pk), "label": str(lead)}
                for lead in prospective_clients
            ],
        }
    )


class ConflictCheckListView(RoleRequiredMixin, ListView):
    template_name = "conflicts/list.html"
    context_object_name = "conflict_checks"
    paginate_by = 25
    allowed_roles = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.LEGAL_ASSISTANT)

    def get_queryset(self):
        return conflict_checks_for_user(self.request.user).select_related(
            "created_by",
            "reviewed_by",
            "client",
            "prospective_client",
        )


class ConflictCheckCreateView(
    RoleRequiredMixin,
    SuccessMessageMixin,
    CreateView,
):
    model = ConflictCheck
    form_class = ConflictCheckForm
    template_name = "conflicts/form.html"
    success_message = "Conflict check submitted for Managing Partner review."
    allowed_roles = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.LEGAL_ASSISTANT)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_success_url(self):
        return reverse("conflicts:detail", kwargs={"pk": self.object.pk})


class ConflictCheckDetailView(RoleRequiredMixin, DetailView):
    model = ConflictCheck
    template_name = "conflicts/detail.html"
    context_object_name = "conflict_check"
    allowed_roles = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.LEGAL_ASSISTANT)

    def get_queryset(self):
        return conflict_checks_for_user(self.request.user).select_related(
            "created_by",
            "reviewed_by",
            "client",
            "prospective_client",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["review_form"] = ConflictReviewForm()
        return context


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
@require_POST
def review(request, pk):
    check = get_object_or_404(conflict_checks_for_user(request.user), pk=pk)
    form = ConflictReviewForm(request.POST)
    if not form.is_valid():
        for error in form.errors.get("decision", ()):
            messages.error(request, error)
        return redirect("conflicts:detail", pk=check.pk)
    try:
        review_conflict_check(
            check_id=check.pk,
            actor=request.user,
            decision=form.cleaned_data["decision"],
            notes=form.cleaned_data["notes"],
        )
    except ValidationError as error:
        for error_message in error.messages:
            messages.error(request, error_message)
        return redirect("conflicts:detail", pk=check.pk)
    messages.success(request, "Conflict check reviewed.")
    return redirect("conflicts:detail", pk=check.pk)
