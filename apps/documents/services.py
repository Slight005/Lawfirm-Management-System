from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError
from django.db import transaction
from django.conf import settings

from apps.accounts.models import Role
from apps.auditlog.services import record_audit_event
from apps.matters.models import Matter, MatterChecklistItem

from .models import Document, DocumentVersion, DocumentVisibility, PersonalDocument
from .selectors import documents_for_user


DOCUMENT_ROLES = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT)


ALLOWED_UPLOAD_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def validate_upload(uploaded_file, *, allow_legacy=False):
    if uploaded_file.size > getattr(settings, "LFMS_MAX_UPLOAD_SIZE", 10 * 1024 * 1024):
        raise ValidationError("The uploaded file exceeds the maximum allowed size.")
    name = (uploaded_file.name or "").lower()
    extension = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if allow_legacy and extension == ".txt":
        return True
    if extension not in ALLOWED_UPLOAD_EXTENSIONS:
        raise ValidationError("Only PDF, JPG, PNG, DOC, and DOCX files are allowed.")
    uploaded_file.seek(0)
    header = uploaded_file.read(16)
    uploaded_file.seek(0)
    valid = False
    if extension == ".pdf":
        valid = header.startswith(b"%PDF")
    elif extension in (".jpg", ".jpeg"):
        valid = header.startswith(b"\xff\xd8\xff")
    elif extension == ".png":
        valid = header.startswith(b"\x89PNG\r\n\x1a\n")
    elif extension == ".doc":
        valid = header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    elif extension == ".docx":
        uploaded_file.seek(0)
        valid = uploaded_file.read(4).startswith(b"PK")
        uploaded_file.seek(0)
    if not valid:
        raise ValidationError("The file content does not match the selected file type.")
    return True


def _validate_matter_access(*, actor, matter):
    if actor.role not in DOCUMENT_ROLES:
        raise PermissionDenied
    if actor.role != Role.SUPER_ADMIN and actor.firm_id != matter.firm_id:
        raise PermissionDenied
    if actor.role in (Role.ADVOCATE, Role.LEGAL_ASSISTANT) and not Matter.objects.for_user(
        actor
    ).filter(pk=matter.pk).exists():
        raise PermissionDenied


def _new_version(*, document, uploaded_file, uploaded_by, notes=""):
    number = (
        document.versions.order_by("-number")
        .values_list("number", flat=True)
        .first()
        or 0
    ) + 1
    version = DocumentVersion(
        document=document,
        number=number,
        file=uploaded_file,
        notes=notes.strip(),
        uploaded_by=uploaded_by,
    )
    version.save()
    return version


@transaction.atomic
def create_personal_document(*, owner, title, uploaded_file):
    if owner.role in (Role.MANAGING_PARTNER, Role.SUPER_ADMIN):
        raise PermissionDenied
    validate_upload(uploaded_file)
    document = PersonalDocument(
        owner=owner,
        firm=owner.firm,
        title=title.strip(),
        file=uploaded_file,
    )
    document.full_clean()
    document.save()
    record_audit_event(
        actor=owner,
        firm=owner.firm,
        action="personal_document.created",
        object_type="PersonalDocument",
        object_id=document.pk,
        metadata={"title": document.title},
    )
    return document


@transaction.atomic
def rename_personal_document(*, document, owner, title):
    if document.owner_id != owner.pk:
        raise PermissionDenied
    document.title = title.strip()
    if not document.title:
        raise ValidationError("Enter a document title.")
    document.save(update_fields=("title", "updated_at"))
    record_audit_event(
        actor=owner,
        firm=owner.firm,
        action="personal_document.renamed",
        object_type="PersonalDocument",
        object_id=document.pk,
        metadata={"title": document.title},
    )
    return document


@transaction.atomic
def delete_personal_document(*, document, owner):
    if document.owner_id != owner.pk:
        raise PermissionDenied
    record_audit_event(
        actor=owner,
        firm=owner.firm,
        action="personal_document.deleted",
        object_type="PersonalDocument",
        object_id=document.pk,
        metadata={"title": document.title},
    )
    document.delete()


@transaction.atomic
def create_document(*, actor, matter, title, visibility, uploaded_file, notes=""):
    _validate_matter_access(actor=actor, matter=matter)
    validate_upload(uploaded_file, allow_legacy=True)
    document = Document(
        firm=matter.firm,
        matter=matter,
        title=title.strip(),
        visibility=visibility,
        created_by=actor,
    )
    document.full_clean()
    document.save()
    version = _new_version(
        document=document,
        uploaded_file=uploaded_file,
        uploaded_by=actor,
        notes=notes,
    )
    record_audit_event(
        actor=actor,
        firm=document.firm,
        action="document.created",
        object_type="Document",
        object_id=document.pk,
        metadata={"version": version.number, "visibility": document.visibility},
    )
    return document, version


@transaction.atomic
def add_document_version(*, document_id, actor, uploaded_file, notes=""):
    validate_upload(uploaded_file, allow_legacy=True)
    try:
        document = documents_for_user(actor).select_for_update().get(pk=document_id)
    except Document.DoesNotExist as error:
        raise PermissionDenied from error
    _validate_matter_access(actor=actor, matter=document.matter)
    version = _new_version(
        document=document,
        uploaded_file=uploaded_file,
        uploaded_by=actor,
        notes=notes,
    )
    record_audit_event(
        actor=actor,
        firm=document.firm,
        action="document.version_added",
        object_type="Document",
        object_id=document.pk,
        metadata={"version": version.number},
    )
    return version


@transaction.atomic
def upload_checklist_document(*, checklist_item_id, actor, uploaded_file):
    if actor.role != Role.ADVOCATE:
        raise PermissionDenied
    accessible_matters = Matter.objects.for_user(actor)
    try:
        item = (
            MatterChecklistItem.objects.select_for_update(of=("self",))
            .select_related("matter", "document")
            .get(
                pk=checklist_item_id,
                firm_id=actor.firm_id,
                matter__in=accessible_matters,
            )
        )
    except MatterChecklistItem.DoesNotExist as error:
        raise PermissionDenied from error

    validate_upload(uploaded_file)
    if item.document_id:
        if item.document.matter_id != item.matter_id:
            raise ValidationError("The checklist document is not linked to this matter.")
        version = add_document_version(
            document_id=item.document_id,
            actor=actor,
            uploaded_file=uploaded_file,
        )
        document = item.document
        is_replacement = True
    else:
        document, version = create_document(
            actor=actor,
            matter=item.matter,
            title=item.name,
            visibility=DocumentVisibility.INTERNAL,
            uploaded_file=uploaded_file,
        )
        item.document = document
        is_replacement = False

    item.status = MatterChecklistItem.Status.RECEIVED
    item.full_clean()
    item.save(update_fields=("document", "status", "updated_at"))
    record_audit_event(
        actor=actor,
        firm=item.firm,
        action="matter_checklist.document_uploaded",
        object_type="MatterChecklistItem",
        object_id=item.pk,
        metadata={
            "document_id": str(document.pk),
            "version": version.number,
            "replacement": is_replacement,
        },
    )
    return item, version


@transaction.atomic
def log_download(*, version, actor):
    document = documents_for_user(actor).filter(pk=version.document_id).first()
    if document is None:
        raise PermissionDenied
    log = version.download_logs.create(user=actor)
    record_audit_event(
        actor=actor,
        firm=document.firm,
        action="document.downloaded",
        object_type="DocumentVersion",
        object_id=version.pk,
        metadata={"version": version.number},
    )
    return log
