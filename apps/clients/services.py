from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils.encoding import force_bytes
from django.utils import timezone
from django.utils.http import urlsafe_base64_encode

from apps.accounts.models import Role, User
from apps.auditlog.services import record_audit_event
from apps.documents.models import DocumentVisibility
from apps.documents.services import create_document, validate_upload
from apps.matters.models import (
    Matter,
    MatterAssignment,
    MatterChecklistItem,
    MatterStatus,
    ChecklistTemplateItem,
)
from apps.conflict_checks.services import run_firm_conflict_check

from .models import (
    Client,
    ClientType,
    LeadStatus,
    ProspectiveClient,
    ReferenceSequence,
    ClientConsentRecord,
)
from .normalization import (
    normalize_email,
    normalize_identifier,
    normalize_phone,
    validate_identifier,
    validate_intake_phone,
    validate_phone,
)
from .selectors import duplicate_client_warnings


_CLIENT_PORTAL_MANAGEMENT_ROLES = (
    Role.SUPER_ADMIN,
    Role.MANAGING_PARTNER,
    Role.SECRETARY,
    Role.LEGAL_ASSISTANT,
    Role.ADVOCATE,
)


def next_reference_code(prefix):
    year = timezone.localdate().year
    sequence, _ = ReferenceSequence.objects.get_or_create(prefix=prefix, year=year)
    sequence = ReferenceSequence.objects.select_for_update().get(pk=sequence.pk)
    sequence.last_value += 1
    sequence.save(update_fields=("last_value",))
    return f"{prefix}-{year}-{sequence.last_value:04d}"


def _normalize_client(client):
    client.id_or_registration_number = validate_identifier(
        client.id_or_registration_number
    )
    client.kra_pin = validate_identifier(client.kra_pin)
    client.phone = validate_phone(client.phone)
    client.id_or_registration_number = normalize_identifier(
        client.id_or_registration_number
    )
    client.kra_pin = normalize_identifier(client.kra_pin)
    client.phone = normalize_phone(client.phone)
    client.email = normalize_email(client.email)


def _normalize_lead(lead):
    lead.phone = validate_phone(lead.phone)
    lead.phone = normalize_phone(lead.phone)
    lead.email = normalize_email(lead.email)


@transaction.atomic
def save_client(client, *, actor=None):
    action = "client.updated" if not client._state.adding else "client.created"
    _normalize_client(client)
    if not client.reference_code:
        client.reference_code = next_reference_code("CL")
    client.full_clean()
    client.save()
    if actor:
        record_audit_event(
            actor=actor,
            firm=client.firm,
            action=action,
            object_type="Client",
            object_id=client.pk,
            metadata={"reference": client.reference_code},
        )
    return client


@transaction.atomic
def get_or_create_client_portal_account(*, actor, client):
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied
    if actor.role not in _CLIENT_PORTAL_MANAGEMENT_ROLES:
        raise PermissionDenied

    client = (
        Client.objects.select_for_update()
        .select_related("firm")
        .get(pk=client.pk)
    )
    if actor.role != Role.SUPER_ADMIN and actor.firm_id != client.firm_id:
        raise PermissionDenied
    if not client.email:
        raise ValidationError("Add a client email address before creating a portal account.")

    email = normalize_email(client.email)
    if client.portal_user_id:
        portal_user = client.portal_user
        if (
            portal_user.role != Role.CLIENT
            or portal_user.firm_id != client.firm_id
            or (portal_user.email or "").casefold() != email.casefold()
        ):
            raise ValidationError(
                "The linked portal account must use the client's email and belong to this firm."
            )
        if not portal_user.is_active:
            raise ValidationError("The linked portal account is inactive.")
        return portal_user, False

    matching_users = list(
        User.objects.select_for_update()
        .filter(Q(email__iexact=email) | Q(username__iexact=email))
        .order_by("pk")[:2]
    )
    if len(matching_users) > 1:
        raise ValidationError(
            "More than one account uses this email address. Ask an administrator to resolve it."
        )

    created = not matching_users
    if created:
        name_parts = client.name.strip().split(maxsplit=1)
        portal_user = User(
            username=email,
            email=email,
            first_name=name_parts[0] if name_parts else "",
            last_name=name_parts[1] if len(name_parts) > 1 else "",
            role=Role.CLIENT,
            firm=client.firm,
        )
        portal_user.set_unusable_password()
        portal_user.full_clean()
        try:
            with transaction.atomic():
                portal_user.save()
        except IntegrityError as error:
            raise ValidationError(
                "A portal account for this email was just created. Reload the client and try again."
            ) from error
    else:
        portal_user = matching_users[0]
        if (
            portal_user.role != Role.CLIENT
            or portal_user.firm_id != client.firm_id
            or (portal_user.email or "").casefold() != email.casefold()
        ):
            raise ValidationError(
                "This email address is already used by an account that cannot be linked to this client."
            )
        if not portal_user.is_active:
            raise ValidationError("The matching portal account is inactive.")
        if Client.objects.filter(portal_user=portal_user).exists():
            raise ValidationError(
                "This portal account is already linked to another client."
            )

    client.portal_user = portal_user
    try:
        with transaction.atomic():
            client.save(update_fields=("portal_user", "updated_at"))
    except IntegrityError as error:
        raise ValidationError(
            "This portal account was linked to another client. Reload the page and try again."
        ) from error
    record_audit_event(
        actor=actor,
        firm=client.firm,
        action=(
            "client.portal_account_created"
            if created
            else "client.portal_account_linked"
        ),
        object_type="Client",
        object_id=client.pk,
        metadata={"portal_user_id": str(portal_user.pk)},
    )
    return portal_user, created


@transaction.atomic
def save_prospective_client(lead, *, actor=None):
    action = "lead.updated" if not lead._state.adding else "lead.created"
    _normalize_lead(lead)
    if not lead.reference_code:
        lead.reference_code = next_reference_code("LEAD")
    lead.full_clean()
    lead.save()
    if actor:
        record_audit_event(
            actor=actor,
            firm=lead.firm,
            action=action,
            object_type="ProspectiveClient",
            object_id=lead.pk,
            metadata={"reference": lead.reference_code},
        )
    return lead


@transaction.atomic
def convert_prospective_client(lead_id, *, user):
    if user.role not in (
        Role.SUPER_ADMIN,
        Role.MANAGING_PARTNER,
        Role.SECRETARY,
        Role.LEGAL_ASSISTANT,
    ):
        raise PermissionDenied

    lead = (
        ProspectiveClient.objects.for_user(user)
        .select_for_update()
        .select_related("firm")
        .get(pk=lead_id)
    )
    if lead.converted_client_id or lead.status == LeadStatus.CONVERTED:
        raise ValidationError("This prospective client has already been converted.")

    warnings = duplicate_client_warnings(
        lead.firm,
        {
            "phone": lead.phone,
            "email": lead.email,
        },
        exclude_lead=lead,
    )
    client = Client(
        firm=lead.firm,
        name=lead.name,
        client_type=lead.client_type,
        phone=lead.phone,
        email=lead.email,
    )
    save_client(client, actor=user)

    lead.converted_client = client
    lead.converted_at = timezone.now()
    lead.status = LeadStatus.CONVERTED
    lead.save(update_fields=("converted_client", "converted_at", "status", "updated_at"))
    record_audit_event(
        actor=user,
        firm=lead.firm,
        action="lead.converted",
        object_type="ProspectiveClient",
        object_id=lead.pk,
        metadata={"client_reference": client.reference_code},
    )
    return client, warnings


@transaction.atomic
def create_advocate_intake(
    *,
    actor,
    name,
    phone="",
    email="",
    category="",
    case_description="",
    other_parties="",
    desired_outcome="",
    previous_lawyers_or_cases="",
    occupation="",
    marital_status="",
    physical_address="",
    postal_address="",
    uploads=None,
    consent_confirmed=False,
    setup_url=None,
    login_url=None,
):
    if actor.role != Role.ADVOCATE:
        raise PermissionDenied
    if not actor.firm_id:
        raise PermissionDenied
    if not consent_confirmed:
        raise ValidationError("Confirm that the client consent was obtained.")
    phone = validate_intake_phone(phone)
    email = normalize_email(email)
    if not email:
        raise ValidationError({"email": "Email address is required."})
    if (
        User.objects.filter(email__iexact=email).exists()
        or User.objects.filter(username__iexact=email).exists()
    ):
        raise ValidationError({"email": "A user account already uses this email address."})

    client = Client(
        firm=actor.firm,
        name=name.strip(),
        client_type=ClientType.INDIVIDUAL,
        phone=phone,
        email=email,
        occupation=occupation.strip(),
        marital_status=marital_status.strip(),
        physical_address=physical_address.strip(),
        address=physical_address.strip(),
        postal_address=postal_address.strip(),
    )
    client.reference_code = next_reference_code("CL")
    client.full_clean()
    client.save()
    ClientConsentRecord.objects.create(
        client=client,
        firm=actor.firm,
        confirmed_by=actor,
        notice_version="kenya-data-protection-act",
    )

    portal_user = None
    if email:
        portal_user = User(
            username=email,
            email=email,
            first_name=name.strip().split(" ", 1)[0],
            last_name=name.strip().split(" ", 1)[1] if " " in name.strip() else "",
            role=Role.CLIENT,
            firm=actor.firm,
        )
        portal_user.set_unusable_password()
        portal_user.full_clean()
        portal_user.save()
        client.portal_user = portal_user
        client.save(update_fields=("portal_user", "updated_at"))

    check = run_firm_conflict_check(
        firm=actor.firm,
        name=name,
        phone=phone,
        email=email,
        other_parties=other_parties,
        actor=actor,
        client=client,
    )
    has_match = check.status != "CLEAR"

    matter = Matter(
        firm=actor.firm,
        client=client,
        conflict_check=check,
        reference_code=next_reference_code("MT"),
        title=name.strip(),
        category=category,
        description=case_description.strip(),
        case_description=case_description.strip(),
        other_parties=other_parties.strip(),
        desired_outcome=desired_outcome.strip(),
        previous_lawyers_or_cases=previous_lawyers_or_cases.strip(),
        responsible_advocate=actor,
        created_by=actor,
        status=(
            MatterStatus.PENDING_CONFLICT_REVIEW
            if has_match
            else MatterStatus.OPEN
        ),
    )
    if not has_match:
        matter.opened_at = timezone.now()
    matter.full_clean()
    matter.save()

    MatterAssignment.objects.create(
        matter=matter,
        user=actor,
        assigned_by=actor,
        assignment_role="Responsible advocate",
        active=True,
    )

    template_items = ChecklistTemplateItem.objects.filter(active=True).filter(
        firm__isnull=True
    ) if hasattr(ChecklistTemplateItem, "firm") else None
    template_items = ChecklistTemplateItem.objects.filter(active=True).filter(
        **{"category__in": ["", category]}
    ).order_by("sort_order")
    for template in template_items:
        MatterChecklistItem.objects.create(
            matter=matter,
            firm=actor.firm,
            name=template.name,
            status=MatterChecklistItem.Status.MISSING,
        )

    custom_items = uploads.pop("_custom_items", []) if uploads else []
    for custom_name in custom_items:
        if custom_name.strip():
            MatterChecklistItem.objects.create(
                matter=matter,
                firm=actor.firm,
                name=custom_name.strip(),
                status=MatterChecklistItem.Status.MISSING,
            )

    if uploads:
        for key, uploaded_file in uploads.items():
            if not uploaded_file:
                continue
            if key.startswith("checklist_"):
                item_id = key[len("checklist_"):]
                item = MatterChecklistItem.objects.filter(
                    pk=item_id,
                    matter=matter,
                    firm=actor.firm,
                ).first()
                if item is None:
                    template = ChecklistTemplateItem.objects.filter(pk=item_id).first()
                    if template:
                        item = MatterChecklistItem.objects.filter(
                            matter=matter,
                            firm=actor.firm,
                            name=template.name,
                        ).first()
                if item is None:
                    raise ValidationError("An uploaded checklist item is not valid.")
                validate_upload(uploaded_file)
                document, _ = create_document(
                    actor=actor,
                    matter=matter,
                    title=item.name,
                    visibility=DocumentVisibility.INTERNAL,
                    uploaded_file=uploaded_file,
                )
                item.document = document
                item.status = MatterChecklistItem.Status.RECEIVED
                item.save(update_fields=("document", "status", "updated_at"))

    record_audit_event(
        actor=actor,
        firm=actor.firm,
        action="client.intake_created",
        object_type="Client",
        object_id=client.pk,
        metadata={
            "reference": client.reference_code,
            "matter_reference": matter.reference_code,
            "conflict_status": check.status,
        },
    )

    if portal_user and setup_url:
        uid = urlsafe_base64_encode(force_bytes(portal_user.pk))
        token = default_token_generator.make_token(portal_user)
        password_url = setup_url.format(uidb64=uid, token=token)
        login_instructions = (
            f"Then sign in to your client portal at {login_url}.\n\n"
            if login_url
            else "Then sign in to LFMS with this email address to access your client portal.\n\n"
        )

        def send_password_email():
            sent = send_mail(
                subject="Set your LFMS portal password",
                message=(
                    f"Hello {name.strip()},\n\n"
                    "Use the one-time link below to set your LFMS portal password:\n\n"
                    f"{password_url}\n\n"
                    f"{login_instructions}"
                    f"Login email: {email}\n\n"
                    "The link expires after three days. Never share this link."
                ),
                from_email=None,
                recipient_list=[email],
                fail_silently=False,
            )
            if sent != 1:
                raise RuntimeError("The configured email backend did not send the message.")
        transaction.on_commit(send_password_email)

    return client, matter, check, portal_user
