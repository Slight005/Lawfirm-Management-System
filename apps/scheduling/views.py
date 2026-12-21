from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.views.generic import FormView, ListView

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin, role_required

from .forms import ScheduleItemForm
from .models import ScheduleCategory
from .selectors import schedule_items_for_user
from .services import (
    HEARING_ACTION_ROLES,
    cancel_schedule_item,
    complete_schedule_item,
    delete_schedule_item,
)


READ_ROLES = (
    Role.SUPER_ADMIN,
    Role.MANAGING_PARTNER,
    Role.ADVOCATE,
    Role.LEGAL_ASSISTANT,
    Role.SECRETARY,
)


def _item_type(value):
    if value not in ScheduleCategory.values:
        raise Http404
    return value


class ScheduleListView(RoleRequiredMixin, ListView):
    template_name = "scheduling/list.html"
    context_object_name = "items"
    paginate_by = 25
    allowed_roles = READ_ROLES

    def get_queryset(self):
        self.item_type = _item_type(self.kwargs["item_type"])
        return schedule_items_for_user(self.request.user).filter(
            item_type=self.item_type
        ).select_related("matter", "matter__client", "assigned_to", "created_by", "firm")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["item_type"] = self.item_type
        context["item_label"] = ScheduleCategory(self.item_type).label
        context["can_create"] = self.request.user.role != Role.ACCOUNTANT
        context["can_manage_hearings"] = self.request.user.role in HEARING_ACTION_ROLES
        return context


class ScheduleCreateView(RoleRequiredMixin, FormView):
    template_name = "scheduling/form.html"
    form_class = ScheduleItemForm
    allowed_roles = READ_ROLES

    def dispatch(self, request, *args, **kwargs):
        self.item_type = _item_type(kwargs["item_type"])
        if self.item_type in (ScheduleCategory.HEARING, ScheduleCategory.COURT_DEADLINE):
            allowed = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT)
        elif self.item_type == ScheduleCategory.APPOINTMENT:
            allowed = (
                Role.SUPER_ADMIN,
                Role.MANAGING_PARTNER,
                Role.ADVOCATE,
                Role.SECRETARY,
                Role.LEGAL_ASSISTANT,
            )
        else:
            allowed = READ_ROLES
        if request.user.is_authenticated and request.user.role not in allowed:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update({"user": self.request.user, "item_type": self.item_type})
        return kwargs

    def form_valid(self, form):
        try:
            self.object = form.save()
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, f"{ScheduleCategory(self.item_type).label} saved.")
        return redirect("scheduling:list", item_type=self.item_type)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["item_type"] = self.item_type
        context["item_label"] = ScheduleCategory(self.item_type).label
        return context


class HearingUpdateView(RoleRequiredMixin, FormView):
    template_name = "scheduling/form.html"
    form_class = ScheduleItemForm
    allowed_roles = HEARING_ACTION_ROLES

    def dispatch(self, request, *args, **kwargs):
        self.item = get_object_or_404(
            schedule_items_for_user(request.user).filter(
                item_type=ScheduleCategory.HEARING
            ),
            pk=kwargs["pk"],
        )
        if self.item.status != "SCHEDULED":
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(
            {
                "user": self.request.user,
                "item_type": ScheduleCategory.HEARING,
                "instance": self.item,
            }
        )
        return kwargs

    def form_valid(self, form):
        try:
            form.save()
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, "Hearing updated.")
        return redirect(
            "scheduling:list",
            item_type=ScheduleCategory.HEARING,
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["item_type"] = ScheduleCategory.HEARING
        context["item_label"] = ScheduleCategory.HEARING.label
        context["form_title"] = "Edit hearing"
        return context


@role_required(*READ_ROLES)
@require_POST
def complete(request, pk):
    get_object_or_404(schedule_items_for_user(request.user), pk=pk)
    try:
        item = complete_schedule_item(item_id=pk, actor=request.user)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, "Schedule item completed.")
    return redirect("scheduling:list", item_type=item.item_type)


@role_required(*HEARING_ACTION_ROLES)
@require_POST
def cancel_hearing(request, pk):
    get_object_or_404(
        schedule_items_for_user(request.user).filter(
            item_type=ScheduleCategory.HEARING
        ),
        pk=pk,
    )
    try:
        cancel_schedule_item(item_id=pk, actor=request.user)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, "Hearing cancelled.")
    return redirect(
        "scheduling:list",
        item_type=ScheduleCategory.HEARING,
    )


@role_required(*HEARING_ACTION_ROLES)
def delete_hearing(request, pk):
    item = (
        schedule_items_for_user(request.user).filter(
            item_type=ScheduleCategory.HEARING
        )
        .filter(pk=pk)
        .first()
    )
    if item is None:
        if request.method == "POST":
            messages.warning(
                request,
                "This hearing is no longer available. It may already have been deleted, "
                "or you may no longer have access.",
            )
            return redirect(
                "scheduling:list",
                item_type=ScheduleCategory.HEARING,
            )
        raise Http404("No hearing matches the given query.")
    if request.method == "POST":
        try:
            delete_schedule_item(item_id=pk, actor=request.user)
        except PermissionDenied:
            messages.warning(
                request,
                "You no longer have permission to delete this hearing.",
            )
            return redirect(
                "scheduling:list",
                item_type=ScheduleCategory.HEARING,
            )
        except ValidationError as error:
            for message in error.messages:
                messages.error(request, message)
        else:
            messages.success(request, "Hearing deleted.")
            return redirect(
                "scheduling:list",
                item_type=ScheduleCategory.HEARING,
            )
    return render(
        request,
        "scheduling/confirm_delete.html",
        {"item": item},
    )
