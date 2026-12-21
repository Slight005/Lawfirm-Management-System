from django import forms
from django.core.exceptions import ValidationError

from apps.accounts.models import Role, User
from apps.core.normalization import validate_phone

from . import services
from .models import Client, LeadStatus, ProspectiveClient
from .normalization import (
    normalize_email,
    validate_identifier,
)
from .selectors import duplicate_client_warnings


class FirmBoundModelForm(forms.ModelForm):
    def __init__(self, *args, user, **kwargs):
        self.user = user
        self.duplicate_warnings = []
        super().__init__(*args, **kwargs)
        if user.role == Role.SUPER_ADMIN:
            if not self.instance._state.adding:
                self.fields["firm"].disabled = True
        else:
            self.fields.pop("firm")
            self.instance.firm = user.firm

    def effective_firm(self, cleaned_data=None):
        if self.user.role != Role.SUPER_ADMIN:
            return self.user.firm
        if cleaned_data and cleaned_data.get("firm"):
            return cleaned_data["firm"]
        return self.instance.firm


class ClientForm(FirmBoundModelForm):
    class Meta:
        model = Client
        fields = (
            "firm",
            "name",
            "client_type",
            "id_or_registration_number",
            "kra_pin",
            "phone",
            "email",
            "address",
            "occupation",
            "marital_status",
            "physical_address",
            "postal_address",
            "portal_user",
        )
        widgets = {
            "firm": forms.Select(attrs={"class": "max-w-sm"}),
            "name": forms.TextInput(attrs={"class": "max-w-md"}),
            "client_type": forms.Select(attrs={"class": "max-w-xs"}),
            "id_or_registration_number": forms.TextInput(
                attrs={
                    "class": "max-w-sm",
                    "pattern": r"[A-Za-z0-9\s./-]*",
                    "title": "Use only letters, numbers, spaces, periods, hyphens, or slashes.",
                }
            ),
            "kra_pin": forms.TextInput(
                attrs={
                    "class": "max-w-xs",
                    "pattern": r"[A-Za-z0-9\s./-]*",
                    "title": "Use only letters, numbers, spaces, periods, hyphens, or slashes.",
                }
            ),
            "phone": forms.TelInput(
                attrs={
                    "class": "max-w-xs",
                    "autocomplete": "tel",
                    "pattern": r"\+?[0-9\s().-]+",
                    "title": "Enter a phone number using 7 to 15 digits.",
                }
            ),
            "email": forms.EmailInput(attrs={"class": "max-w-md"}),
            "address": forms.Textarea(attrs={"rows": 3, "class": "max-w-lg"}),
            "occupation": forms.TextInput(attrs={"class": "max-w-md"}),
            "marital_status": forms.TextInput(attrs={"class": "max-w-xs"}),
            "physical_address": forms.Textarea(
                attrs={"rows": 3, "class": "max-w-lg"}
            ),
            "postal_address": forms.Textarea(
                attrs={"rows": 2, "class": "max-w-lg"}
            ),
            "portal_user": forms.Select(attrs={"class": "max-w-md"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.user.role == Role.ADVOCATE:
            for field_name in (
                "id_or_registration_number",
                "kra_pin",
                "portal_user",
            ):
                self.fields.pop(field_name, None)
        selected_firm_id = self.effective_firm_id()
        if "portal_user" in self.fields:
            portal_users = User.objects.filter(role=Role.CLIENT)
            if selected_firm_id:
                portal_users = portal_users.filter(firm_id=selected_firm_id)
            elif self.user.role != Role.SUPER_ADMIN:
                portal_users = portal_users.none()
            portal_users = portal_users.select_related("firm").order_by(
                "last_name", "first_name", "username"
            )
            portal_field = self.fields["portal_user"]
            portal_field.queryset = portal_users
            portal_field.label_from_instance = self._portal_user_label
            if not portal_users.exists():
                portal_field.empty_label = (
                    "No portal accounts available for this firm"
                    if selected_firm_id
                    else "No portal accounts available"
                )
                portal_field.help_text = (
                    "Client portal accounts are created during client intake."
                )
            else:
                portal_field.empty_label = "Select an account (optional)"
        if not self.instance._state.adding and selected_firm_id:
            self.duplicate_warnings = duplicate_client_warnings(
                self.instance.firm,
                {
                    "id_or_registration_number": self.instance.id_or_registration_number,
                    "kra_pin": self.instance.kra_pin,
                    "phone": self.instance.phone,
                    "email": self.instance.email,
                },
                exclude_client=self.instance,
            )

    def effective_firm_id(self):
        if self.user.role != Role.SUPER_ADMIN:
            return self.user.firm_id
        if self.is_bound:
            submitted_firm = self.data.get(self.add_prefix("firm"))
            if submitted_firm:
                try:
                    return self.fields["firm"].clean(submitted_firm).pk
                except ValidationError:
                    return None
        return self.instance.firm_id

    def _portal_user_label(self, portal_user):
        display_name = portal_user.get_full_name().strip() or portal_user.username
        if portal_user.email:
            display_name = f"{display_name} ({portal_user.email})"
        if self.user.role == Role.SUPER_ADMIN and portal_user.firm_id:
            display_name = f"{display_name} - {portal_user.firm.name}"
        return display_name

    def clean_id_or_registration_number(self):
        return validate_identifier(
            self.cleaned_data.get("id_or_registration_number")
        )

    def clean_kra_pin(self):
        return validate_identifier(self.cleaned_data.get("kra_pin"))

    def clean_phone(self):
        return validate_phone(self.cleaned_data.get("phone"))

    def clean_email(self):
        return normalize_email(self.cleaned_data.get("email"))

    def clean(self):
        cleaned_data = super().clean()
        firm = self.effective_firm(cleaned_data)
        portal_user = cleaned_data.get("portal_user")
        if portal_user and (
            portal_user.role != Role.CLIENT or portal_user.firm_id != getattr(firm, "pk", None)
        ):
            self.add_error(
                "portal_user",
                "The linked portal account must have the Client role and belong to this firm.",
            )
        if firm:
            self.duplicate_warnings = duplicate_client_warnings(
                firm,
                cleaned_data,
                exclude_client=self.instance if not self.instance._state.adding else None,
            )
        return cleaned_data

    def save(self, commit=True):
        client = super().save(commit=False)
        if self.user.role != Role.SUPER_ADMIN:
            client.firm = self.user.firm
        if commit:
            services.save_client(client, actor=self.user)
            self.save_m2m()
        return client


class ProspectiveClientForm(FirmBoundModelForm):
    class Meta:
        model = ProspectiveClient
        fields = (
            "firm",
            "name",
            "client_type",
            "phone",
            "email",
            "enquiry_summary",
            "source",
            "status",
        )
        widgets = {
            "enquiry_summary": forms.Textarea(attrs={"rows": 4}),
            "phone": forms.TelInput(
                attrs={
                    "autocomplete": "tel",
                    "pattern": r"\+?[0-9\s().-]+",
                    "title": "Enter a phone number using 7 to 15 digits.",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance._state.adding and self.instance.converted_client_id:
            self.fields["status"].disabled = True
            self.duplicate_warnings = duplicate_client_warnings(
                self.instance.firm,
                {"phone": self.instance.phone, "email": self.instance.email},
                exclude_lead=self.instance,
            )
        else:
            self.fields["status"].choices = tuple(
                choice
                for choice in self.fields["status"].choices
                if choice[0] != LeadStatus.CONVERTED
            )

    def clean_phone(self):
        return validate_phone(self.cleaned_data.get("phone"))

    def clean_email(self):
        return normalize_email(self.cleaned_data.get("email"))

    def clean_status(self):
        status = self.cleaned_data["status"]
        if status == LeadStatus.CONVERTED and not self.instance.converted_client_id:
            raise ValidationError("Use the convert action to create a client from this lead.")
        return status

    def clean(self):
        cleaned_data = super().clean()
        firm = self.effective_firm(cleaned_data)
        if firm:
            self.duplicate_warnings = duplicate_client_warnings(
                firm,
                cleaned_data,
                exclude_lead=self.instance if not self.instance._state.adding else None,
            )
        return cleaned_data

    def save(self, commit=True):
        lead = super().save(commit=False)
        if self.user.role != Role.SUPER_ADMIN:
            lead.firm = self.user.firm
        if commit:
            services.save_prospective_client(lead, actor=self.user)
            self.save_m2m()
        return lead
