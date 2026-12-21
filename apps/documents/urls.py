from django.urls import path

from .views import (
    DocumentCreateView,
    DocumentDetailView,
    DocumentListView,
    DocumentVersionCreateView,
    download_version,
    rename_personal_document,
    delete_personal_document,
)

app_name = "documents"

urlpatterns = [
    path("", DocumentListView.as_view(), name="list"),
    path("new/", DocumentCreateView.as_view(), name="create"),
    path("personal/<uuid:pk>/rename/", rename_personal_document, name="personal-rename"),
    path("personal/<uuid:pk>/delete/", delete_personal_document, name="personal-delete"),
    path("<uuid:pk>/", DocumentDetailView.as_view(), name="detail"),
    path("<uuid:pk>/versions/new/", DocumentVersionCreateView.as_view(), name="version-create"),
    path("versions/<uuid:pk>/download/", download_version, name="download"),
]
