import logging
from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.http import JsonResponse
from django.db.models import Q
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.http import require_GET, require_POST
from smtplib import SMTPException
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.accounts.models import Role, User
from apps.accounts.permissions import RoleRequiredMixin, role_required
from apps.core.urls import build_absolute_url

from . import services
from .forms import ClientForm, ProspectiveClientForm
from apps.matters.models import ChecklistTemplateItem, MatterCategory
from .models import Client, ClientType, LeadStatus, ProspectiveClient
from .selectors import (
    clients_for_user,
    filter_clients,
    filter_prospective_clients,
    prospective_clients_for_user,
)


logger = logging.getLogger(__name__)


CLIENT_READ_ROLES = (
    Role.SUPER_ADMIN,
    Role.MANAGING_PARTNER,
    Role.SECRETARY,
    Role.LEGAL_ASSISTANT,
    Role.ACCOUNTANT,
    Role.ADVOCATE,
)
CLIENT_WRITE_ROLES = (
    Role.SUPER_ADMIN,
    Role.MANAGING_PARTNER,
    Role.SECRETARY,
    Role.LEGAL_ASSISTANT,
    Role.ADVOCATE,
)
LEAD_ROLES = CLIENT_WRITE_ROLES


class ClientListView(RoleRequiredMixin, ListView):
    template_name = "clients/client_list.html"
    context_object_name = "clients"
    paginate_by = 25
    allowed_roles = CLIENT_READ_ROLES

    def get_queryset(self):
        queryset = clients_for_user(self.request.user).select_related("firm")
        if self.request.user.role == Role.ACCOUNTANT:
            queryset = queryset.defer(
                "id_or_registration_number",
                "kra_pin",
                "address",
            )
        elif self.request.user.role == Role.ADVOCATE:
            queryset = queryset.defer("id_or_registration_number", "kra_pin")
        self.search_query = self.request.GET.get("q", "").strip()
        self.client_type_filter = self.request.GET.get("type", "").strip()
        return filter_clients(
            queryset,
            search=self.search_query,
            client_type=self.client_type_filter,
            include_sensitive=self.request.user.role not in (Role.ACCOUNTANT, Role.ADVOCATE),
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.search_query
        context["client_type_filter"] = self.client_type_filter
        context["client_types"] = ClientType.choices
        context["billing_view_only"] = self.request.user.role == Role.ACCOUNTANT
        return context


class ClientDetailView(RoleRequiredMixin, DetailView):
    context_object_name = "client"
    allowed_roles = CLIENT_READ_ROLES

    def get_queryset(self):
        if self.request.user.role in (Role.ACCOUNTANT, Role.ADVOCATE):
            return clients_for_user(self.request.user).defer(
                "id_or_registration_number",
                "kra_pin",
                "portal_user",
            )
        return clients_for_user(self.request.user).select_related("firm", "portal_user")

    def get_template_names(self):
        if self.request.user.role == Role.ACCOUNTANT:
            return ["clients/client_billing_detail.html"]
        return ["clients/client_detail.html"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.documents.models import Document
        from apps.scheduling.models import ScheduleItem
        from apps.matters.models import CaseUpdate
        matters = self.object.matters.all().select_related(
            "firm", "responsible_advocate", "conflict_check"
        ).prefetch_related(
            "checklist_items",
            "documents__versions",
            "schedule_items",
            "case_updates",
        )
        if self.request.user.role == Role.ADVOCATE:
            matters = matters.filter(
                Q(responsible_advocate=self.request.user)
                | Q(assignments__user=self.request.user, assignments__active=True)
            ).distinct()
        context["profile_matters"] = matters
        context["profile_documents"] = Document.objects.filter(matter__in=matters).select_related(
            "matter"
        ).prefetch_related("versions")
        context["profile_schedules"] = ScheduleItem.objects.filter(matter__in=matters)
        context["profile_updates"] = CaseUpdate.objects.filter(matter__in=matters)
        return context


class DuplicateWarningMixin:
    def form_valid(self, form):
        for warning in form.duplicate_warnings:
            messages.warning(self.request, warning)
        return super().form_valid(form)


class ClientFormMixin:
    form_class = ClientForm
    allowed_roles = CLIENT_WRITE_ROLES

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_success_url(self):
        return reverse("clients:client-detail", kwargs={"pk": self.object.pk})


class ClientCreateView(
    DuplicateWarningMixin,
    RoleRequiredMixin,
    SuccessMessageMixin,
    ClientFormMixin,
    CreateView,
):
    model = Client
    template_name = "clients/client_form.html"
    success_message = "Client saved."
    allowed_roles = CLIENT_WRITE_ROLES

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.object.email:
            try:
                portal_user, created = services.get_or_create_client_portal_account(
                    actor=self.request.user,
                    client=self.object,
                )
            except ValidationError as error:
                for message in error.messages:
                    messages.error(self.request, message)
            else:
                if created or not portal_user.has_usable_password():
                    try:
                        _email_client_portal_setup_link(
                            self.request,
                            portal_user,
                        )
                    except (OSError, SMTPException, RuntimeError, ValueError):
                        logger.exception(
                            "Could not send a client portal setup email for client %s.",
                            self.object.pk,
                        )
                        messages.error(
                            self.request,
                            "The client was saved, but the portal login link could not be sent. "
                            "Retry from the client profile.",
                        )
                    else:
                        messages.success(
                            self.request,
                            f"Portal login setup link sent to {portal_user.email}.",
                        )
                else:
                    messages.info(
                        self.request,
                        "A portal account was linked. The client can sign in with their existing password.",
                    )
        return response


class ClientUpdateView(
    DuplicateWarningMixin,
    RoleRequiredMixin,
    SuccessMessageMixin,
    ClientFormMixin,
    UpdateView,
):
    model = Client
    template_name = "clients/client_form.html"
    success_message = "Client updated."
    allowed_roles = CLIENT_WRITE_ROLES

    def get_queryset(self):
        return clients_for_user(self.request.user)


@role_required(*CLIENT_WRITE_ROLES)
@require_POST
def resend_client_setup_email(request, pk):
    client = get_object_or_404(
        clients_for_user(request.user).select_related("firm", "portal_user"),
        pk=pk,
    )
    try:
        portal_user, _ = services.get_or_create_client_portal_account(
            actor=request.user,
            client=client,
        )
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
        return redirect("clients:client-detail", pk=pk)

    try:
        _email_client_portal_setup_link(request, portal_user)
    except (OSError, SMTPException, RuntimeError, ValueError):
        logger.exception(
            "Could not send a client portal setup email for client %s.",
            client.pk,
        )
        messages.error(
            request,
            "The portal login link could not be sent. Check the email settings and try again.",
        )
    else:
        messages.success(
            request,
            f"Portal login setup link sent to {portal_user.email}.",
        )
    return redirect("clients:client-detail", pk=pk)


def _email_client_portal_setup_link(request, portal_user):
    uid = urlsafe_base64_encode(force_bytes(portal_user.pk))
    token = default_token_generator.make_token(portal_user)
    setup_path = reverse(
        "account-password-setup",
        kwargs={"uidb64": uid, "token": token},
    )
    setup_url = build_absolute_url(request, setup_path)

    from apps.accounts.services import email_client_password_setup_link

    email_client_password_setup_link(
        actor=request.user,
        client_user=portal_user,
        setup_url=setup_url,
        login_url=build_absolute_url(request, reverse("login")),
    )


@role_required(Role.ADVOCATE)
def advocate_intake(request):
    if not request.user.firm_id:
        raise PermissionDenied

    category = request.POST.get("category") or request.GET.get("category") or MatterCategory.GENERAL
    general_items = ChecklistTemplateItem.objects.filter(active=True, category="")
    category_items = ChecklistTemplateItem.objects.filter(active=True, category=category)
    items = list(general_items.order_by("sort_order")) + list(category_items.order_by("sort_order"))

    if request.method == "POST":
        uploads = {}
        custom_items = [
            value.strip()
            for value in request.POST.getlist("custom_items")
            if value.strip()
        ]
        for key, uploaded_file in request.FILES.items():
            uploads[key] = uploaded_file
        uploads["_custom_items"] = custom_items
        setup_path = reverse(
            "account-password-setup",
            kwargs={"uidb64": "{uidb64}", "token": "{token}"},
        )
        setup_url = build_absolute_url(request, setup_path)
        try:
            client, matter, check, portal_user = services.create_advocate_intake(
                actor=request.user,
                name=request.POST.get("name", ""),
                phone=request.POST.get("phone", ""),
                email=request.POST.get("email", ""),
                category=category,
                case_description=request.POST.get("case_description", ""),
                other_parties=request.POST.get("other_parties", ""),
                desired_outcome=request.POST.get("desired_outcome", ""),
                previous_lawyers_or_cases=request.POST.get("previous_lawyers_or_cases", ""),
                occupation=request.POST.get("occupation", ""),
                marital_status=request.POST.get("marital_status", ""),
                physical_address=request.POST.get("physical_address", ""),
                postal_address=request.POST.get("postal_address", ""),
                uploads=uploads,
                consent_confirmed=request.POST.get("consent_confirmed") == "on",
                setup_url=setup_url,
                login_url=build_absolute_url(request, reverse("login")),
            )
        except ValidationError as error:
            for message in error.messages:
                messages.error(request, message)
        except (OSError, SMTPException, RuntimeError):
            messages.error(request, "The client was created, but the password email could not be sent.")
        else:
            messages.success(request, "Client intake saved.")
            return redirect("clients:client-detail", pk=client.pk)

    return render(
        request,
        "clients/client_intake.html",
        {
            "category": category,
            "categories": MatterCategory.choices,
            "checklist_items": items,
            "posted": request.POST if request.method == "POST" else {},
        },
    )


@role_required(Role.ADVOCATE)
@require_GET
def advocate_intake_checklist(request):
    category = request.GET.get("category", MatterCategory.GENERAL)
    if category not in MatterCategory.values:
        return JsonResponse({"items": []}, status=400)
    items = (
        list(ChecklistTemplateItem.objects.filter(active=True, category="").order_by("sort_order"))
        + list(ChecklistTemplateItem.objects.filter(active=True, category=category).order_by("sort_order"))
    )
    return JsonResponse(
        {
            "items": [
                {"id": str(item.pk), "name": item.name}
                for item in items
            ]
        }
    )


@role_required(Role.ADVOCATE)
@require_GET
def advocate_intake_email_available(request):
    email = (request.GET.get("email") or "").strip().lower()
    if not email:
        return JsonResponse({"available": True})
    exists = (
        User.objects.filter(email__iexact=email).exists()
        or User.objects.filter(username__iexact=email).exists()
    )
    return JsonResponse(
        {
            "available": not exists,
            "message": (
                "A user account already uses this email address."
                if exists
                else ""
            ),
        }
    )


class ProspectiveClientListView(RoleRequiredMixin, ListView):
    template_name = "clients/lead_list.html"
    context_object_name = "leads"
    paginate_by = 25
    allowed_roles = LEAD_ROLES

    def get_queryset(self):
        queryset = prospective_clients_for_user(self.request.user).select_related(
            "firm",
            "converted_client",
        )
        self.search_query = self.request.GET.get("q", "").strip()
        self.status_filter = self.request.GET.get("status", "").strip()
        return filter_prospective_clients(
            queryset,
            search=self.search_query,
            status=self.status_filter,
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.search_query
        context["status_filter"] = self.status_filter
        context["lead_statuses"] = LeadStatus.choices
        return context


class ProspectiveClientDetailView(RoleRequiredMixin, DetailView):
    template_name = "clients/lead_detail.html"
    context_object_name = "lead"
    allowed_roles = LEAD_ROLES

    def get_queryset(self):
        return prospective_clients_for_user(self.request.user).select_related(
            "firm",
            "converted_client",
        )


class ProspectiveClientFormMixin:
    form_class = ProspectiveClientForm
    allowed_roles = LEAD_ROLES

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_success_url(self):
        return reverse("clients:lead-detail", kwargs={"pk": self.object.pk})


class ProspectiveClientCreateView(
    DuplicateWarningMixin,
    RoleRequiredMixin,
    SuccessMessageMixin,
    ProspectiveClientFormMixin,
    CreateView,
):
    model = ProspectiveClient
    template_name = "clients/lead_form.html"
    success_message = "Prospective client saved."
    allowed_roles = LEAD_ROLES


class ProspectiveClientUpdateView(
    DuplicateWarningMixin,
    RoleRequiredMixin,
    SuccessMessageMixin,
    ProspectiveClientFormMixin,
    UpdateView,
):
    model = ProspectiveClient
    template_name = "clients/lead_form.html"
    success_message = "Prospective client updated."
    allowed_roles = LEAD_ROLES

    def get_queryset(self):
        return prospective_clients_for_user(self.request.user)


@role_required(*LEAD_ROLES)
@require_POST
def convert_prospective_client(request, pk):
    get_object_or_404(prospective_clients_for_user(request.user), pk=pk)
    try:
        client, warnings = services.convert_prospective_client(pk, user=request.user)
    except ValidationError as error:
        for error_message in error.messages:
            messages.error(request, error_message)
        return redirect("clients:lead-detail", pk=pk)

    for warning in warnings:
        messages.warning(request, warning)
    messages.success(request, "Prospective client converted.")
    return redirect("clients:client-detail", pk=client.pk)


def _matters_accessible_for_profile(user):
    from apps.matters.models import Matter

    if user.role in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.LEGAL_ASSISTANT):
        return Matter.objects.for_user(user)
    if user.role == Role.ADVOCATE and user.firm_id:
        return Matter.objects.filter(firm_id=user.firm_id).filter(
            Q(responsible_advocate=user)
            | Q(assignments__user=user, assignments__active=True)
        ).distinct()
    return Matter.objects.none()


@role_required(Role.ADVOCATE)
@require_POST
def upload_checklist_document(request, pk):
    from apps.documents.services import upload_checklist_document as upload_service
    from apps.matters.models import MatterChecklistItem
    item = get_object_or_404(
        MatterChecklistItem.objects.filter(
            firm_id=request.user.firm_id,
            matter__in=_matters_accessible_for_profile(request.user),
        ).select_related("matter"),
        pk=pk,
    )
    uploaded_file = request.FILES.get("file")
    if uploaded_file is None:
        messages.error(request, "Choose a document to upload.")
        return redirect("clients:client-detail", pk=item.matter.client_id)

    try:
        upload_service(
            checklist_item_id=item.pk,
            actor=request.user,
            uploaded_file=uploaded_file,
        )
    except ValidationError as error:
        for error_message in error.messages:
            messages.error(request, error_message)
    else:
        messages.success(request, f"{item.name} document uploaded.")
    return redirect("clients:client-detail", pk=item.matter.client_id)


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT)
@require_POST
def toggle_document_visibility(request, pk):
    from apps.documents.models import DocumentVisibility
    from apps.documents.selectors import documents_for_user
    from apps.auditlog.services import record_audit_event
    document = get_object_or_404(documents_for_user(request.user), pk=pk)
    document.visibility = (
        DocumentVisibility.CLIENT_VISIBLE
        if document.visibility == DocumentVisibility.INTERNAL
        else DocumentVisibility.INTERNAL
    )
    document.save(update_fields=("visibility", "updated_at"))
    record_audit_event(
        actor=request.user,
        firm=document.firm,
        action="document.visibility_toggled",
        object_type="Document",
        object_id=document.pk,
        metadata={"visibility": document.visibility},
    )
    return redirect("clients:client-detail", pk=document.matter.client_id)


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT)
@require_POST
def toggle_schedule_visibility(request, pk):
    from apps.scheduling.models import ScheduleItem
    from apps.auditlog.services import record_audit_event
    schedule = get_object_or_404(
        ScheduleItem.objects.filter(matter__in=_matters_accessible_for_profile(request.user)),
        pk=pk,
    )
    schedule.visible_to_client = not schedule.visible_to_client
    schedule.save(update_fields=("visible_to_client", "updated_at"))
    record_audit_event(
        actor=request.user,
        firm=schedule.firm,
        action="schedule.visibility_toggled",
        object_type="ScheduleItem",
        object_id=schedule.pk,
        metadata={"visible_to_client": schedule.visible_to_client},
    )
    return redirect("clients:client-detail", pk=schedule.matter.client_id)


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT)
@require_POST
def toggle_case_update_visibility(request, pk):
    from apps.matters.models import CaseUpdate
    from apps.auditlog.services import record_audit_event
    update = get_object_or_404(
        CaseUpdate.objects.filter(matter__in=_matters_accessible_for_profile(request.user)),
        pk=pk,
    )
    update.visible_to_client = not update.visible_to_client
    update.save(update_fields=("visible_to_client", "updated_at"))
    record_audit_event(
        actor=request.user,
        firm=update.firm,
        action="case_update.visibility_toggled",
        object_type="CaseUpdate",
        object_id=update.pk,
        metadata={"visible_to_client": update.visible_to_client},
    )
    return redirect("clients:client-detail", pk=update.matter.client_id)
