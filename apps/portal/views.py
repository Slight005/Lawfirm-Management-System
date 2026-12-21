from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET
from django.views.generic import FormView, ListView, TemplateView

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin
from apps.billing.selectors import invoices_for_user
from apps.clients.models import Client
from apps.documents.selectors import documents_for_user
from apps.notifications.selectors import notifications_for_user
from apps.scheduling.models import ScheduleItem
from apps.matters.models import CaseUpdate

from .forms import MatterMessageForm
from .selectors import (
    matters_for_messaging,
    messages_for_user,
    unread_messages_for_user,
)
from .services import mark_messages_read


@login_required
@require_GET
def unread_counts(request):
    message_count = unread_messages_for_user(request.user).count()
    notification_count = (
        notifications_for_user(request.user).filter(read_at__isnull=True).count()
    )
    return JsonResponse(
        {
            "messages": message_count,
            "notifications": notification_count,
            "total": message_count + notification_count,
        }
    )


class ClientPortalView(RoleRequiredMixin, TemplateView):
    template_name = "portal/home.html"
    allowed_roles = (Role.CLIENT,)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        client = Client.objects.filter(portal_user=self.request.user).select_related("firm").first()
        context["client_record"] = client
        context["matters"] = client.matters.all().order_by("-created_at") if client else []
        context["portal_documents"] = documents_for_user(self.request.user).select_related(
            "matter"
        ).prefetch_related("versions")
        context["portal_invoices"] = invoices_for_user(self.request.user).select_related(
            "client", "matter"
        )
        context["portal_schedules"] = (
            ScheduleItem.objects.filter(
                matter__client=client,
                visible_to_client=True,
                status="SCHEDULED",
            )
            .select_related("matter", "assigned_to")
            .order_by("scheduled_for")
            if client
            else ScheduleItem.objects.none()
        )
        context["portal_updates"] = CaseUpdate.objects.filter(
            matter__client=client,
            visible_to_client=True,
        ).select_related("matter").order_by("-created_at") if client else CaseUpdate.objects.none()
        return context


class MatterMessageListView(RoleRequiredMixin, ListView):
    template_name = "portal/messages.html"
    context_object_name = "messages_list"
    paginate_by = 50
    allowed_roles = (
        Role.SUPER_ADMIN,
        Role.MANAGING_PARTNER,
        Role.ADVOCATE,
        Role.LEGAL_ASSISTANT,
        Role.CLIENT,
    )

    def get_queryset(self):
        visible_messages = messages_for_user(self.request.user)
        replies = (
            visible_messages.filter(reply_to__isnull=False)
            .select_related("sender")
            .order_by("created_at")
        )
        return (
            visible_messages.filter(reply_to__isnull=True)
            .select_related("matter", "sender", "matter__client")
            .prefetch_related(Prefetch("replies", queryset=replies))
            .order_by("-created_at")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        thread_messages = []
        for message in context["messages_list"]:
            thread_messages.append(message)
            thread_messages.extend(message.replies.all())
        mark_messages_read(
            reader=self.request.user,
            messages=thread_messages,
        )
        return context


class MatterMessageCreateView(RoleRequiredMixin, FormView):
    template_name = "portal/message_form.html"
    form_class = MatterMessageForm
    allowed_roles = (
        Role.SUPER_ADMIN,
        Role.MANAGING_PARTNER,
        Role.ADVOCATE,
        Role.LEGAL_ASSISTANT,
        Role.CLIENT,
    )

    def get_matter(self):
        return get_object_or_404(
            matters_for_messaging(self.request.user),
            pk=self.kwargs["matter_id"],
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update({"user": self.request.user, "matter": self.get_matter()})
        return kwargs

    def form_valid(self, form):
        try:
            form.save()
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, "Message sent.")
        return redirect("portal:messages")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["matter"] = self.get_matter()
        return context
