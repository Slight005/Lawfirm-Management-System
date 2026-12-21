from smtplib import SMTPException

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction

from apps.auditlog.services import record_audit_event
from apps.firms.models import Firm

from .models import Role, User


_FIRM_STAFF_ROLES = (
    Role.ADVOCATE,
    Role.LEGAL_ASSISTANT,
    Role.SECRETARY,
    Role.ACCOUNTANT,
)


def get_or_create_firm(name):
    if isinstance(name, Firm):
        return name

    firm_name = str(name or "").strip()
    if not firm_name:
        raise ValidationError("Enter a firm name.")

    existing_firm = Firm.objects.filter(name__iexact=firm_name).first()
    if existing_firm:
        return existing_firm

    firm, _ = Firm.objects.get_or_create(name=firm_name)
    return firm


@transaction.atomic
def create_staff_member(
    *,
    actor,
    username,
    first_name,
    last_name,
    email,
    phone,
    role,
    firm=None,
):
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied

    if actor.role == Role.SUPER_ADMIN:
        allowed_roles = (Role.MANAGING_PARTNER, *_FIRM_STAFF_ROLES)
        target_firm = get_or_create_firm(firm)
    elif actor.role == Role.MANAGING_PARTNER:
        if not actor.firm_id:
            raise PermissionDenied
        allowed_roles = _FIRM_STAFF_ROLES
        target_firm = actor.firm
    else:
        raise PermissionDenied

    if role not in allowed_roles:
        raise PermissionDenied

    if User.objects.filter(username__iexact=username).exists():
        raise ValidationError(
            {"username": "A user with this username already exists."}
        )

    staff = User(
        username=username,
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone=phone,
        role=role,
        firm=target_firm,
    )
    staff.set_unusable_password()
    try:
        with transaction.atomic():
            staff.save()
    except IntegrityError as exc:
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError(
                {"username": "A user with this username already exists."}
            ) from exc
        raise
    record_audit_event(
        actor=actor,
        firm=target_firm,
        action="STAFF_CREATED",
        object_type="User",
        object_id=staff.pk,
        metadata={"role": staff.role},
    )
    return staff


def record_password_setup_link_issued(*, actor, staff):
    _validate_password_setup_link_access(actor=actor, staff=staff)

    record_audit_event(
        actor=actor,
        firm=staff.firm,
        action="STAFF_PASSWORD_SETUP_LINK_ISSUED",
        object_type="User",
        object_id=staff.pk,
        metadata={"purpose": "password_setup_or_reset"},
    )


def _validate_password_setup_link_access(*, actor, staff):
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied
    if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
        raise PermissionDenied
    if not staff.firm_id or staff.role in (Role.CLIENT, Role.SUPER_ADMIN):
        raise PermissionDenied
    if actor.role == Role.MANAGING_PARTNER and actor.firm_id != staff.firm_id:
        raise PermissionDenied


def email_password_setup_link(*, actor, staff, setup_url):
    _validate_password_setup_link_access(actor=actor, staff=staff)
    if not staff.email:
        raise ValidationError("This staff member has no email address on file.")

    recipient_name = staff.get_full_name() or staff.username
    sent_count = send_mail(
        subject="Your LFMS password setup link",
        message=(
            f"Hello {recipient_name},\n\n"
            "Use the one-time link below to set or reset your LFMS password:\n\n"
            f"{setup_url}\n\n"
            "The link expires after three days. If you did not expect this email, "
            "contact your firm administrator."
        ),
        from_email=None,
        recipient_list=[staff.email],
        fail_silently=False,
    )
    if sent_count != 1:
        raise SMTPException("The configured email backend did not send the message.")

    record_audit_event(
        actor=actor,
        firm=staff.firm,
        action="STAFF_PASSWORD_SETUP_EMAIL_SENT",
        object_type="User",
        object_id=staff.pk,
        metadata={"purpose": "password_setup_or_reset"},
    )


def email_client_password_setup_link(*, actor, client_user, setup_url, login_url):
    allowed_roles = (
        Role.SUPER_ADMIN,
        Role.MANAGING_PARTNER,
        Role.SECRETARY,
        Role.LEGAL_ASSISTANT,
        Role.ADVOCATE,
    )
    if not getattr(actor, "is_authenticated", False) or actor.role not in allowed_roles:
        raise PermissionDenied
    if actor.role != Role.SUPER_ADMIN and actor.firm_id != client_user.firm_id:
        raise PermissionDenied
    if client_user.role != Role.CLIENT:
        raise PermissionDenied
    if not client_user.is_active:
        raise ValidationError("This client portal account is inactive.")
    if not client_user.email:
        raise ValidationError("This client has no email address on file.")
    sent_count = send_mail(
        subject="Set your LFMS portal password",
        message=(
            f"Hello {client_user.get_full_name() or client_user.username},\n\n"
            "Use the one-time link below to set your LFMS portal password:\n\n"
            f"{setup_url}\n\n"
            "After setting your password, sign in to your client portal at:\n"
            f"{login_url}\n\n"
            f"Login email: {client_user.email}\n\n"
            "The link expires after three days. Never share this link."
        ),
        from_email=None,
        recipient_list=[client_user.email],
        fail_silently=False,
    )
    if sent_count != 1:
        raise SMTPException("The configured email backend did not send the message.")
    record_audit_event(
        actor=actor,
        firm=client_user.firm,
        action="CLIENT_PASSWORD_SETUP_EMAIL_SENT",
        object_type="User",
        object_id=client_user.pk,
        metadata={"purpose": "password_setup_or_reset"},
    )


@transaction.atomic
def update_staff_member(*, actor, staff, data):
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied
    if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
        raise PermissionDenied
    if staff.role in (Role.CLIENT, Role.SUPER_ADMIN) or not staff.firm_id:
        raise PermissionDenied
    if actor.role == Role.MANAGING_PARTNER and actor.firm_id != staff.firm_id:
        raise PermissionDenied

    previous_firm = staff.firm
    for field in ("username", "first_name", "last_name", "email", "phone", "role", "is_active"):
        setattr(staff, field, data[field])
    if actor.role == Role.SUPER_ADMIN:
        staff.firm = get_or_create_firm(data["firm"])
    staff.save()
    record_audit_event(
        actor=actor,
        firm=previous_firm,
        action="STAFF_UPDATED",
        object_type="User",
        object_id=staff.pk,
        metadata={"role": staff.role, "firm_id": str(staff.firm_id)},
    )
    return staff


@transaction.atomic
def deactivate_staff_member(*, actor, staff):
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied
    if actor.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
        raise PermissionDenied
    if staff.pk == actor.pk or staff.role in (Role.CLIENT, Role.SUPER_ADMIN) or not staff.firm_id:
        raise PermissionDenied
    if actor.role == Role.MANAGING_PARTNER and actor.firm_id != staff.firm_id:
        raise PermissionDenied

    staff.is_active = False
    staff.save(update_fields=("is_active",))
    record_audit_event(
        actor=actor,
        firm=staff.firm,
        action="STAFF_DEACTIVATED",
        object_type="User",
        object_id=staff.pk,
        metadata={"role": staff.role},
    )
