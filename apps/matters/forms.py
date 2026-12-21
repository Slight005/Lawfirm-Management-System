from django import forms

from apps.accounts.models import Role, User
from apps.clients.models import Client
from apps.conflict_checks.models import ConflictCheck, ConflictStatus
from apps.firms.models import Firm

from . import services


class MatterForm(forms.Form):
    firm = forms.ModelChoiceField(queryset=Firm.objects.all(), required=False)
    client = forms.ModelChoiceField(queryset=Client.objects.none())
    conflict_check = forms.ModelChoiceField(queryset=ConflictCheck.objects.none())
    title = forms.CharField(max_length=200)
    practice_area = forms.CharField(max_length=100, required=False)
    description = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 4}))

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["firm"].required = user.role == Role.SUPER_ADMIN
        firm_id = user.firm_id
        if user.role == Role.SUPER_ADMIN:
            self.fields["client"].queryset = Client.objects.all()
            self.fields["conflict_check"].queryset = ConflictCheck.objects.filter(
                status=ConflictStatus.CLEAR
            )
        else:
            self.fields.pop("firm")
            self.fields["client"].queryset = Client.objects.filter(firm_id=firm_id)
            self.fields["conflict_check"].queryset = ConflictCheck.objects.filter(
                firm_id=firm_id,
                status=ConflictStatus.CLEAR,
            )

    def clean(self):
        cleaned_data = super().clean()
        firm = (
            cleaned_data.get("firm")
            if self.user.role == Role.SUPER_ADMIN
            else self.user.firm
        )
        for field in ("client", "conflict_check"):
            record = cleaned_data.get(field)
            if record and firm and record.firm_id != firm.pk:
                self.add_error(field, "Select a record from the matter's firm.")
        return cleaned_data

    def save(self):
        firm = (
            self.cleaned_data["firm"]
            if self.user.role == Role.SUPER_ADMIN
            else self.user.firm
        )
        return services.create_matter_assessment(
            firm=firm,
            client=self.cleaned_data["client"],
            conflict_check=self.cleaned_data["conflict_check"],
            title=self.cleaned_data["title"],
            practice_area=self.cleaned_data.get("practice_area", ""),
            description=self.cleaned_data.get("description", ""),
            created_by=self.user,
        )


class MatterAssignmentForm(forms.Form):
    user = forms.ModelChoiceField(queryset=User.objects.none())
    assignment_role = forms.CharField(max_length=30, required=False)

    def __init__(self, *args, matter, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = User.objects.filter(
            firm_id=matter.firm_id,
            role__in=(Role.ADVOCATE, Role.LEGAL_ASSISTANT),
            is_active=True,
        ).order_by("last_name", "first_name", "username")


class MatterClosureForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))
