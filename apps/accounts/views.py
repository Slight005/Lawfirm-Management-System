import logging
from smtplib import SMTPException

from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.generic import ListView
from django.views.decorators.http import require_POST

from apps.clients.selectors import dashboard_counts
from apps.core.urls import build_absolute_url

from .forms import StaffCreationForm, StaffProfileForm
from .models import Role, User
from .permissions import RoleRequiredMixin, role_required
from .services import (
    deactivate_staff_member,
    email_password_setup_link,
    record_password_setup_link_issued,
    update_staff_member,
)


logger = logging.getLogger(__name__)


ROLE_DASHBOARDS = {
    Role.SUPER_ADMIN: {
        "dashboard_title": "System dashboard",
        "dashboard_intro": "System-wide workspace for the super administrator.",
    },
    Role.MANAGING_PARTNER: {
        "dashboard_title": "Firm dashboard",
        "dashboard_intro": "Firm workspace for the managing partner.",
    },
    Role.ADVOCATE: {
        "dashboard_title": "Practice dashboard",
        "dashboard_intro": "Workspace for the advocate.",
    },
    Role.LEGAL_ASSISTANT: {
        "dashboard_title": "Support dashboard",
        "dashboard_intro": "Workspace for the legal assistant.",
    },
    Role.SECRETARY: {
        "dashboard_title": "Front desk dashboard",
        "dashboard_intro": "Workspace for the secretary and receptionist.",
    },
    Role.ACCOUNTANT: {
        "dashboard_title": "Finance dashboard",
        "dashboard_intro": "Workspace for the accountant.",
    },
}


@role_required(*Role.values)
def dashboard(request):
    if request.user.role == Role.CLIENT:
        return redirect("portal:home")
    context = {
        **ROLE_DASHBOARDS[request.user.role],
        **dashboard_counts(request.user),
    }
    return render(
        request,
        "accounts/dashboard.html",
        context,
    )


def home(request):
    if request.user.is_authenticated:
        return dashboard(request)
    return render(request, "home.html")


class StaffListView(RoleRequiredMixin, ListView):
    template_name = "accounts/staff_list.html"
    context_object_name = "staff_members"
    paginate_by = 25
    allowed_roles = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER)

    def get_queryset(self):
        staff = User.objects.for_user(self.request.user).exclude(role=Role.CLIENT)
        self.search_query = self.request.GET.get("q", "").strip()
        if self.search_query:
            staff = staff.filter(
                Q(username__icontains=self.search_query)
                | Q(first_name__icontains=self.search_query)
                | Q(last_name__icontains=self.search_query)
                | Q(email__icontains=self.search_query)
            )
        return staff.order_by("last_name", "first_name", "username")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.search_query
        context["can_manage_profiles"] = self.request.user.role in (
            Role.SUPER_ADMIN,
            Role.MANAGING_PARTNER,
        )
        context["staff_setup_url"] = self.request.session.pop(
            "staff_setup_url", None
        )
        setup_staff_id = self.request.session.pop("staff_setup_staff_id", None)
        context["staff_setup_staff"] = (
            User.objects.filter(pk=setup_staff_id).first()
            if setup_staff_id
            else None
        )
        return context


def _password_setup_url(request, staff):
    uid = urlsafe_base64_encode(force_bytes(staff.pk))
    token = default_token_generator.make_token(staff)
    return build_absolute_url(
        request,
        reverse(
            "staff-password-setup",
            kwargs={"uidb64": uid, "token": token},
        )
    )


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
def staff_create(request):
    if request.user.role == Role.MANAGING_PARTNER and not request.user.firm_id:
        raise PermissionDenied

    form = StaffCreationForm(
        request.POST or None,
        actor=request.user,
    )
    if request.method == "POST" and form.is_valid():
        try:
            staff = form.save()
        except ValidationError as exc:
            if hasattr(exc, "error_dict"):
                for field, errors in exc.error_dict.items():
                    field_name = field if field in form.fields else None
                    for error in errors:
                        form.add_error(field_name, error)
            else:
                form.add_error(None, exc)
        else:
            request.session["staff_setup_url"] = _password_setup_url(request, staff)
            request.session["staff_setup_staff_id"] = str(staff.pk)
            messages.success(
                request,
                f"Staff account for {staff.get_full_name()} has been created.",
            )
            return redirect("staff-list")

    return render(
        request,
        "accounts/staff_form.html",
        {"form": form, "firms": form.firms},
    )


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
def staff_edit(request, pk):
    if request.user.role == Role.MANAGING_PARTNER and not request.user.firm_id:
        raise PermissionDenied
    staff = get_object_or_404(
        User.objects.for_user(request.user)
        .exclude(role__in=(Role.CLIENT, Role.SUPER_ADMIN))
        .filter(firm__isnull=False)
        .exclude(pk=request.user.pk),
        pk=pk,
    )
    form = StaffProfileForm(
        request.POST or None,
        instance=staff,
        actor=request.user,
    )
    if request.method == "POST" and form.is_valid():
        update_staff_member(
            actor=request.user,
            staff=staff,
            data=form.cleaned_data,
        )
        messages.success(request, f"Profile for {staff.get_full_name()} has been updated.")
        return redirect("staff-list")
    return render(
        request,
        "accounts/profile_form.html",
        {"form": form, "staff": staff, "firms": form.firms},
    )


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
def staff_delete(request, pk):
    if request.user.role == Role.MANAGING_PARTNER and not request.user.firm_id:
        raise PermissionDenied
    staff = get_object_or_404(
        User.objects.for_user(request.user)
        .exclude(role__in=(Role.CLIENT, Role.SUPER_ADMIN))
        .filter(firm__isnull=False)
        .exclude(pk=request.user.pk),
        pk=pk,
    )
    if request.method == "POST":
        deactivate_staff_member(actor=request.user, staff=staff)
        messages.success(
            request,
            f"Profile for {staff.get_full_name()} has been deactivated.",
        )
        return redirect("staff-list")
    return render(request, "accounts/profile_confirm_delete.html", {"staff": staff})


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
@require_POST
def staff_password_setup(request, pk):
    if request.user.role == Role.MANAGING_PARTNER and not request.user.firm_id:
        raise PermissionDenied
    staff = get_object_or_404(
        User.objects.for_user(request.user).exclude(
            role__in=(Role.CLIENT, Role.SUPER_ADMIN)
        ).filter(firm__isnull=False),
        pk=pk,
    )
    record_password_setup_link_issued(actor=request.user, staff=staff)
    request.session["staff_setup_url"] = _password_setup_url(request, staff)
    messages.success(
        request,
        f"A password setup link has been generated for {staff.get_full_name()}.",
    )
    return redirect("staff-list")


@role_required(Role.SUPER_ADMIN, Role.MANAGING_PARTNER)
@require_POST
def staff_password_setup_email(request, pk):
    if request.user.role == Role.MANAGING_PARTNER and not request.user.firm_id:
        raise PermissionDenied
    staff = get_object_or_404(
        User.objects.for_user(request.user).exclude(
            role__in=(Role.CLIENT, Role.SUPER_ADMIN)
        ).filter(firm__isnull=False),
        pk=pk,
    )

    email_configuration_error = None
    if settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend":
        if settings.EMAIL_PROVIDER == "resend" and not settings.EMAIL_HOST_PASSWORD:
            email_configuration_error = (
                "Resend is selected but RESEND_API_KEY is missing from .env."
            )
        elif (
            settings.EMAIL_PROVIDER == "smtp"
            and settings.EMAIL_HOST.lower() in {"localhost", "127.0.0.1"}
            and not settings.EMAIL_HOST_USER
            and not settings.EMAIL_HOST_PASSWORD
        ):
            email_configuration_error = (
                "Email is not configured: SMTP is using the local default "
                f"{settings.EMAIL_HOST}:{settings.EMAIL_PORT}. Configure a real SMTP "
                "provider or set EMAIL_PROVIDER=resend and RESEND_API_KEY."
            )

    if email_configuration_error:
        messages.error(
            request,
            email_configuration_error,
        )
        return redirect("staff-list")

    try:
        email_password_setup_link(
            actor=request.user,
            staff=staff,
            setup_url=_password_setup_url(request, staff),
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    except (OSError, SMTPException, ValueError):
        logger.exception("Could not send a staff password setup email.")
        messages.error(
            request,
            "The email could not be sent. Check the email server settings and try again.",
        )
    else:
        messages.success(
            request,
            f"Password setup email sent to {staff.email}.",
        )
    return redirect("staff-list")


def permission_denied(request, exception=None):
    return render(request, "errors/403.html", status=403)


def page_not_found(request, exception=None):
    return render(request, "errors/404.html", status=404)
