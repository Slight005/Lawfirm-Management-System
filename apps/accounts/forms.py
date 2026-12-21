from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.normalization import validate_phone
from apps.firms.models import Firm

from .models import Role, User
from .services import create_staff_member, get_or_create_firm


class EmailOrUsernameAuthenticationForm(AuthenticationForm):
    error_messages = AuthenticationForm.error_messages.copy()
    error_messages["invalid_login"] = (
        "Please enter a correct email or username and password. "
        "Passwords are case-sensitive."
    )


class StaffCreationForm(forms.Form):
    username = forms.CharField(max_length=150)
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TelInput(
            attrs={
                "autocomplete": "tel",
                "pattern": r"\+?[0-9\s().-]+",
                "title": "Enter a phone number using 7 to 15 digits.",
            }
        ),
    )
    role = forms.ChoiceField()
    firm = forms.CharField(
        max_length=200,
        help_text="Enter a firm name; a new firm is created if it does not already exist.",
    )

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.firms = Firm.objects.order_by("name")
        allowed_roles = [Role.ADVOCATE, Role.LEGAL_ASSISTANT, Role.SECRETARY, Role.ACCOUNTANT]
        if actor.role == Role.SUPER_ADMIN:
            allowed_roles.insert(0, Role.MANAGING_PARTNER)
        else:
            self.fields.pop("firm")

        self.fields["role"].choices = [
            (role, Role(role).label) for role in allowed_roles
        ]

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("A user with this username already exists.")
        return username

    def clean_first_name(self):
        return self.cleaned_data["first_name"].strip()

    def clean_last_name(self):
        return self.cleaned_data["last_name"].strip()

    def clean_phone(self):
        return validate_phone(self.cleaned_data["phone"])

    def clean_email(self):
        return self.cleaned_data["email"].strip()

    def clean_firm(self):
        firm_name = self.cleaned_data["firm"].strip()
        if not firm_name:
            raise ValidationError("Enter a firm name.")
        return firm_name

    def save(self):
        return create_staff_member(
            actor=self.actor,
            username=self.cleaned_data["username"],
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            email=self.cleaned_data["email"],
            phone=self.cleaned_data["phone"],
            role=self.cleaned_data["role"],
            firm=(
                self.cleaned_data["firm"]
                if self.actor.role == Role.SUPER_ADMIN
                else None
            ),
        )


class StaffProfileForm(forms.ModelForm):
    firm = forms.CharField(
        max_length=200,
        help_text="Enter a firm name; a new firm is created if it does not already exist.",
    )

    class Meta:
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
            "role",
            "is_active",
        )
        widgets = {
            "phone": forms.TelInput(
                attrs={
                    "autocomplete": "tel",
                    "pattern": r"\+?[0-9\s().-]+",
                    "title": "Enter a phone number using 7 to 15 digits.",
                }
            ),
        }

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.firms = Firm.objects.order_by("name")
        allowed_roles = [Role.ADVOCATE, Role.LEGAL_ASSISTANT, Role.SECRETARY, Role.ACCOUNTANT]
        if actor.role == Role.SUPER_ADMIN:
            allowed_roles.insert(0, Role.MANAGING_PARTNER)
            self.initial["firm"] = self.instance.firm.name
        else:
            self.fields.pop("firm")
        self.fields["role"].choices = [
            (role, Role(role).label) for role in allowed_roles
        ]

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exclude(
            pk=self.instance.pk
        ).exists():
            raise ValidationError("A user with this username already exists.")
        return username

    def clean_phone(self):
        return validate_phone(self.cleaned_data["phone"])

    def clean_firm(self):
        if self.actor.role != Role.SUPER_ADMIN:
            return self.instance.firm
        firm_name = self.cleaned_data["firm"].strip()
        if not firm_name:
            raise ValidationError("Enter a firm name.")
        return firm_name

    @transaction.atomic
    def save(self, commit=True):
        profile = super().save(commit=False)
        if self.actor.role == Role.SUPER_ADMIN:
            profile.firm = get_or_create_firm(self.cleaned_data["firm"])
        if commit:
            profile.save()
        return profile
