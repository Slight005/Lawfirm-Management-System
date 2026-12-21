from django.urls import path

from .views import (
    ClientCreateView,
    ClientDetailView,
    ClientListView,
    ClientUpdateView,
    ProspectiveClientCreateView,
    ProspectiveClientDetailView,
    ProspectiveClientListView,
    ProspectiveClientUpdateView,
    convert_prospective_client,
    advocate_intake,
    toggle_document_visibility,
    toggle_schedule_visibility,
    toggle_case_update_visibility,
    resend_client_setup_email,
    advocate_intake_checklist,
    advocate_intake_email_available,
    upload_checklist_document,
)

app_name = "clients"

urlpatterns = [
    path("", ClientListView.as_view(), name="client-list"),
    path("intake/", advocate_intake, name="client-intake"),
    path("intake/checklist/", advocate_intake_checklist, name="client-intake-checklist"),
    path("intake/email-available/", advocate_intake_email_available, name="client-intake-email-available"),
    path("checklist/<uuid:pk>/upload/", upload_checklist_document, name="checklist-upload"),
    path("<uuid:pk>/resend-password/", resend_client_setup_email, name="resend-client-password"),
    path("visibility/document/<uuid:pk>/", toggle_document_visibility, name="toggle-document-visibility"),
    path("visibility/schedule/<uuid:pk>/", toggle_schedule_visibility, name="toggle-schedule-visibility"),
    path("visibility/update/<uuid:pk>/", toggle_case_update_visibility, name="toggle-case-update-visibility"),
    path("new/", ClientCreateView.as_view(), name="client-create"),
    path("<uuid:pk>/", ClientDetailView.as_view(), name="client-detail"),
    path("<uuid:pk>/edit/", ClientUpdateView.as_view(), name="client-update"),
    path("leads/", ProspectiveClientListView.as_view(), name="lead-list"),
    path("leads/new/", ProspectiveClientCreateView.as_view(), name="lead-create"),
    path("leads/<uuid:pk>/", ProspectiveClientDetailView.as_view(), name="lead-detail"),
    path(
        "leads/<uuid:pk>/edit/",
        ProspectiveClientUpdateView.as_view(),
        name="lead-update",
    ),
    path(
        "leads/<uuid:pk>/convert/",
        convert_prospective_client,
        name="lead-convert",
    ),
]
