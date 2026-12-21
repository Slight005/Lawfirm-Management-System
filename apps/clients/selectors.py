from django.db.models import Q

from apps.accounts.models import Role

from .models import Client, ClientType, LeadStatus, ProspectiveClient
from .normalization import normalize_email, normalize_identifier, normalize_phone


def clients_for_user(user):
    if getattr(user, "is_authenticated", False) and user.role == Role.ADVOCATE:
        if not user.firm_id:
            return Client.objects.none()
        return Client.objects.filter(
            Q(firm_id=user.firm_id)
            & (
                Q(matters__responsible_advocate=user)
                | Q(matters__assignments__user=user, matters__assignments__active=True)
            )
        ).distinct()
    return Client.objects.for_user(user)


def prospective_clients_for_user(user):
    return ProspectiveClient.objects.for_user(user)


def dashboard_counts(user):
    if user.role in (
        Role.SUPER_ADMIN,
        Role.MANAGING_PARTNER,
        Role.SECRETARY,
        Role.LEGAL_ASSISTANT,
        Role.ACCOUNTANT,
    ):
        clients = clients_for_user(user)
        counts = {"client_count": clients.count(), "lead_count": None}
        if user.role != Role.ACCOUNTANT:
            counts["lead_count"] = prospective_clients_for_user(user).count()
        return counts
    return {"client_count": None, "lead_count": None}


def duplicate_client_warnings(
    firm,
    values,
    *,
    exclude_client=None,
    exclude_lead=None,
):
    if firm is None:
        return []

    clients = Client.objects.filter(firm=firm)
    leads = ProspectiveClient.objects.filter(firm=firm)
    if exclude_client is not None:
        clients = clients.exclude(pk=exclude_client.pk)
    if exclude_lead is not None:
        leads = leads.exclude(pk=exclude_lead.pk)

    warnings = []
    identity_number = normalize_identifier(values.get("id_or_registration_number"))
    if identity_number and clients.filter(
        id_or_registration_number__iexact=identity_number
    ).exists():
        warnings.append("A client with this ID or registration number is already recorded in this firm.")

    kra_pin = normalize_identifier(values.get("kra_pin"))
    if kra_pin and clients.filter(kra_pin__iexact=kra_pin).exists():
        warnings.append("A client with this KRA PIN is already recorded in this firm.")

    phone = normalize_phone(values.get("phone"))
    if phone and (
        clients.filter(phone=phone).exists() or leads.filter(phone=phone).exists()
    ):
        warnings.append("A client or prospective client with this phone number is already recorded in this firm.")

    email = normalize_email(values.get("email"))
    if email and (
        clients.filter(email__iexact=email).exists()
        or leads.filter(email__iexact=email).exists()
    ):
        warnings.append("A client or prospective client with this email is already recorded in this firm.")

    return warnings


def filter_clients(queryset, *, search="", client_type="", include_sensitive=True):
    search = (search or "").strip()
    if search:
        filters = (
            Q(reference_code__icontains=search)
            | Q(name__icontains=search)
            | Q(phone__icontains=search)
            | Q(email__icontains=search)
        )
        if include_sensitive:
            filters |= Q(id_or_registration_number__icontains=search)
            filters |= Q(kra_pin__icontains=search)
        queryset = queryset.filter(filters)
    if client_type in ClientType.values:
        queryset = queryset.filter(client_type=client_type)
    return queryset


def filter_prospective_clients(queryset, *, search="", status=""):
    search = (search or "").strip()
    if search:
        queryset = queryset.filter(
            Q(reference_code__icontains=search)
            | Q(name__icontains=search)
            | Q(phone__icontains=search)
            | Q(email__icontains=search)
            | Q(enquiry_summary__icontains=search)
        )
    if status in LeadStatus.values:
        queryset = queryset.filter(status=status)
    return queryset
