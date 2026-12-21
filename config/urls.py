from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import include, path, reverse_lazy

from apps.accounts.views import (
    StaffListView,
    home,
    staff_create,
    staff_delete,
    staff_edit,
    staff_password_setup_email,
    staff_password_setup,
)
from apps.accounts.forms import EmailOrUsernameAuthenticationForm

urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "login/",
        auth.LoginView.as_view(
            template_name="accounts/login.html",
            redirect_authenticated_user=True,
            form_class=EmailOrUsernameAuthenticationForm,
        ),
        name="login",
    ),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path(
        "clients/",
        include(("apps.clients.urls", "clients"), namespace="clients"),
    ),
    path(
        "conflicts/",
        include(("apps.conflict_checks.urls", "conflicts"), namespace="conflicts"),
    ),
    path("matters/", include(("apps.matters.urls", "matters"), namespace="matters")),
    path(
        "schedule/",
        include(("apps.scheduling.urls", "scheduling"), namespace="scheduling"),
    ),
    path(
        "documents/",
        include(("apps.documents.urls", "documents"), namespace="documents"),
    ),
    path(
        "billing/",
        include(("apps.billing.urls", "billing"), namespace="billing"),
    ),
    path(
        "portal/",
        include(("apps.portal.urls", "portal"), namespace="portal"),
    ),
    path(
        "notifications/",
        include(("apps.notifications.urls", "notifications"), namespace="notifications"),
    ),
    path(
        "research/",
        include(("apps.research.urls", "research"), namespace="research"),
    ),
    path(
        "reports/",
        include(("apps.reports.urls", "reports"), namespace="reports"),
    ),
    path(
        "audit/",
        include(("apps.auditlog.urls", "auditlog"), namespace="auditlog"),
    ),
    path("staff/", StaffListView.as_view(), name="staff-list"),
    path("staff/add/", staff_create, name="staff-create"),
    path("staff/<uuid:pk>/edit/", staff_edit, name="staff-edit"),
    path("staff/<uuid:pk>/delete/", staff_delete, name="staff-delete"),
    path(
        "staff/<uuid:pk>/password-setup/",
        staff_password_setup,
        name="staff-password-setup-link",
    ),
    path(
        "staff/<uuid:pk>/password-setup/email/",
        staff_password_setup_email,
        name="staff-password-setup-email",
    ),
    path(
        "account/set-password/<uidb64>/<token>/",
        auth.PasswordResetConfirmView.as_view(
            template_name="accounts/set_password.html",
            success_url=reverse_lazy("login"),
        ),
        name="account-password-setup",
    ),
    path(
        "staff/set-password/<uidb64>/<token>/",
        auth.PasswordResetConfirmView.as_view(
            template_name="accounts/set_password.html",
            success_url=reverse_lazy("login"),
        ),
        name="staff-password-setup",
    ),
    path("", home, name="dashboard"),
]

handler403 = "apps.accounts.views.permission_denied"
handler404 = "apps.accounts.views.page_not_found"
