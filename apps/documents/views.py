from pathlib import Path

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import DetailView, FormView, ListView

from apps.accounts.models import Role
from apps.accounts.permissions import RoleRequiredMixin, role_required

from .forms import (
    DocumentVersionForm,
    PersonalDocumentRenameForm,
    PersonalDocumentUploadForm,
)
from .models import DocumentVisibility, DocumentVersion, PersonalDocument
from .selectors import documents_for_user
from .services import log_download
from . import services


DOCUMENT_ROLES = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT)
DOWNLOAD_ROLES = (*DOCUMENT_ROLES, Role.CLIENT)


class DocumentListView(RoleRequiredMixin, ListView):
    template_name = "documents/list.html"
    context_object_name = "personal_documents"
    paginate_by = 25
    allowed_roles = (
        Role.ADVOCATE,
        Role.LEGAL_ASSISTANT,
        Role.SECRETARY,
        Role.ACCOUNTANT,
        Role.CLIENT,
    )

    def get_queryset(self):
        return PersonalDocument.objects.filter(owner=self.request.user)


class DocumentDetailView(RoleRequiredMixin, DetailView):
    template_name = "documents/detail.html"
    context_object_name = "document"
    allowed_roles = DOCUMENT_ROLES

    def get_queryset(self):
        return documents_for_user(self.request.user).select_related(
            "matter", "matter__client"
        ).prefetch_related("versions__uploaded_by", "versions__download_logs__user")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["version_form"] = DocumentVersionForm(
            document=self.object,
            user=self.request.user,
        )
        context["client_visible"] = (
            self.object.visibility == DocumentVisibility.CLIENT_VISIBLE
        )
        return context


class DocumentCreateView(RoleRequiredMixin, FormView):
    form_class = PersonalDocumentUploadForm
    template_name = "documents/form.html"
    allowed_roles = (
        Role.ADVOCATE,
        Role.LEGAL_ASSISTANT,
        Role.SECRETARY,
        Role.ACCOUNTANT,
        Role.CLIENT,
    )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["owner"] = self.request.user
        return kwargs

    def form_valid(self, form):
        try:
            form.save()
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, "Document uploaded.")
        return redirect("documents:list")


class DocumentVersionCreateView(RoleRequiredMixin, FormView):
    form_class = DocumentVersionForm
    template_name = "documents/version_form.html"
    allowed_roles = DOCUMENT_ROLES

    def get_document(self):
        return get_object_or_404(documents_for_user(self.request.user), pk=self.kwargs["pk"])

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update({"document": self.get_document(), "user": self.request.user})
        return kwargs

    def form_valid(self, form):
        try:
            form.save()
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, "New document version uploaded.")
        return redirect("documents:detail", pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["document"] = self.get_document()
        return context

@role_required(Role.ADVOCATE, Role.LEGAL_ASSISTANT, Role.SECRETARY, Role.ACCOUNTANT, Role.CLIENT)
@require_POST
def rename_personal_document(request, pk):
    document = get_object_or_404(PersonalDocument.objects.filter(owner=request.user), pk=pk)
    form = PersonalDocumentRenameForm(request.POST)
    if form.is_valid():
        try:
            services.rename_personal_document(
                document=document,
                owner=request.user,
                title=form.cleaned_data["title"],
            )
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        else:
            messages.success(request, "Document renamed.")
    else:
        for error in form.errors.values():
            messages.error(request, "; ".join(error))
    return redirect("documents:list")


@role_required(Role.ADVOCATE, Role.LEGAL_ASSISTANT, Role.SECRETARY, Role.ACCOUNTANT, Role.CLIENT)
@require_POST
def delete_personal_document(request, pk):
    document = get_object_or_404(PersonalDocument.objects.filter(owner=request.user), pk=pk)
    services.delete_personal_document(document=document, owner=request.user)
    messages.success(request, "Document deleted.")
    return redirect("documents:list")


@role_required(*DOWNLOAD_ROLES)
@require_GET
def download_version(request, pk):
    version = get_object_or_404(
        DocumentVersion.objects.select_related("document"),
        pk=pk,
        document__in=documents_for_user(request.user),
    )
    try:
        file_handle = version.file.open("rb")
    except FileNotFoundError as error:
        raise Http404("The stored document file is unavailable.") from error
    log_download(version=version, actor=request.user)
    return FileResponse(
        file_handle,
        as_attachment=True,
        filename=Path(version.file.name).name,
    )
