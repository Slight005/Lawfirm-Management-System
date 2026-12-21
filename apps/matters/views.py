from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import DetailView, FormView, ListView
from django.views.decorators.http import require_POST

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin, role_required

from .forms import MatterAssignmentForm, MatterClosureForm, MatterForm
from .models import MatterStatus
from .selectors import matters_for_user
from .services import (
    approve_engagement,
    assign_matter,
    close_matter,
    submit_matter_for_approval,
)


MATTER_READ_ROLES = (
    Role.SUPER_ADMIN,
    Role.MANAGING_PARTNER,
    Role.ADVOCATE,
    Role.LEGAL_ASSISTANT,
)


class MatterListView(RoleRequiredMixin, ListView):
    template_name = "matters/list.html"
    context_object_name = "matters"
    paginate_by = 25
    allowed_roles = MATTER_READ_ROLES

    def get_queryset(self):
        return matters_for_user(self.request.user).select_related("client", "firm")


class MatterCreateView(RoleRequiredMixin, FormView):
    form_class = MatterForm
    template_name = "matters/form.html"
    allowed_roles = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        try:
            self.object = form.save()
        except ValidationError as error:
            for error_message in error.messages:
                form.add_error(None, error_message)
            return self.form_invalid(form)
        messages.success(self.request, "Matter assessment created.")
        return redirect("matters:detail", pk=self.object.pk)


class MatterDetailView(RoleRequiredMixin, DetailView):
    template_name = "matters/detail.html"
    context_object_name = "matter"
    allowed_roles = MATTER_READ_ROLES

    def get_queryset(self):
        return matters_for_user(self.request.user).select_related(
            "client",
            "conflict_check",
            "created_by",
            "engagement_approved_by",
            "closed_by",
        ).prefetch_related("assignments__user")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        can_manage = self.request.user.role in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
        context["can_manage"] = can_manage
        context["assignment_form"] = (
            MatterAssignmentForm(matter=self.object)
            if can_manage and self.object.status == MatterStatus.OPEN
            else None
        )
        context["closure_form"] = (
            MatterClosureForm()
            if can_manage
            and self.object.status in (MatterStatus.OPEN, MatterStatus.RESOLVED)
            else None
        )
        return context


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
@require_POST
def submit_for_approval(request, pk):
    get_object_or_404(matters_for_user(request.user), pk=pk)
    try:
        submit_matter_for_approval(matter_id=pk, actor=request.user)
    except ValidationError as error:
        for error_message in error.messages:
            messages.error(request, error_message)
    else:
        messages.success(request, "Matter submitted for engagement approval.")
    return redirect("matters:detail", pk=pk)


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
@require_POST
def approve(request, pk):
    get_object_or_404(matters_for_user(request.user), pk=pk)
    try:
        approve_engagement(matter_id=pk, actor=request.user)
    except ValidationError as error:
        for error_message in error.messages:
            messages.error(request, error_message)
    else:
        messages.success(request, "Engagement approved and matter opened.")
    return redirect("matters:detail", pk=pk)


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
@require_POST
def assign(request, pk):
    matter = get_object_or_404(matters_for_user(request.user), pk=pk)
    form = MatterAssignmentForm(request.POST, matter=matter)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect("matters:detail", pk=pk)
    try:
        assign_matter(
            matter_id=pk,
            user_id=form.cleaned_data["user"].pk,
            actor=request.user,
            assignment_role=form.cleaned_data["assignment_role"],
        )
    except ValidationError as error:
        for error_message in error.messages:
            messages.error(request, error_message)
    else:
        messages.success(request, "Matter assignment saved.")
    return redirect("matters:detail", pk=pk)


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
@require_POST
def close(request, pk):
    get_object_or_404(matters_for_user(request.user), pk=pk)
    form = MatterClosureForm(request.POST)
    if not form.is_valid():
        messages.error(request, "A closure reason is required.")
        return redirect("matters:detail", pk=pk)
    try:
        close_matter(matter_id=pk, actor=request.user, reason=form.cleaned_data["reason"])
    except ValidationError as error:
        for error_message in error.messages:
            messages.error(request, error_message)
    else:
        messages.success(request, "Matter closed.")
    return redirect("matters:detail", pk=pk)
