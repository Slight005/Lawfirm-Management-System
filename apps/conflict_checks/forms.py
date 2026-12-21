from django import forms

from apps.accounts.models import Role
from apps.clients.models import Client, ProspectiveClient
from apps.clients.selectors import clients_for_user, prospective_clients_for_user
from apps.firms.models import Firm

from . import services
from .models import ConflictCheck, ConflictStatus


class ConflictCheckForm(forms.ModelForm):
    class Meta:
        model = ConflictCheck
        fields = ("firm", "subject_name", "client", "prospective_client")

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["client"].empty_label = "Select a client (optional)"
        self.fields["prospective_client"].empty_label = (
            "Select a prospective client (optional)"
        )
        if user.role == Role.SUPER_ADMIN:
            self.fields["firm"].queryset = Firm.objects.order_by("name")
            self.fields["firm"].empty_label = "Select a firm"
            if not self.fields["firm"].queryset.exists():
                self.fields["firm"].help_text = (
                    "No firms are configured yet. Add a firm in Administration "
                    "before creating a conflict check."
                )
            selected_firm_id = self.data.get(
                self.add_prefix("firm"),
                self.initial.get("firm", self.instance.firm_id),
            )
            selected_firm = Firm.objects.filter(pk=selected_firm_id).first()
            if selected_firm:
                self.fields["client"].queryset = Client.objects.filter(
                    firm=selected_firm
                ).order_by("name", "reference_code")
                self.fields["prospective_client"].queryset = (
                    ProspectiveClient.objects.filter(firm=selected_firm).order_by(
                        "name", "reference_code"
                    )
                )
            else:
                self.fields["client"].queryset = Client.objects.none()
                self.fields["prospective_client"].queryset = (
                    ProspectiveClient.objects.none()
                )
                self.fields["client"].empty_label = "Select a firm first"
                self.fields["prospective_client"].empty_label = "Select a firm first"
                self.fields["client"].help_text = (
                    "Choose a firm to load its client records."
                )
                self.fields["prospective_client"].help_text = (
                    "Choose a firm to load its prospective client records."
                )
        else:
            self.fields.pop("firm")
            self.instance.firm = user.firm
            self.fields["client"].queryset = clients_for_user(user)
            self.fields["prospective_client"].queryset = prospective_clients_for_user(user)
            if not self.fields["client"].queryset.exists():
                self.fields["client"].empty_label = "No clients available"
                self.fields["client"].help_text = (
                    "There are no client records available in your firm yet."
                )
            if not self.fields["prospective_client"].queryset.exists():
                self.fields["prospective_client"].empty_label = (
                    "No prospective clients available"
                )
                self.fields["prospective_client"].help_text = (
                    "There are no prospective client records available in your firm yet."
                )

    def clean(self):
        cleaned_data = super().clean()
        firm = cleaned_data.get("firm") if self.user.role == Role.SUPER_ADMIN else self.user.firm
        if firm is None:
            self.add_error(None, "Your account must be associated with a firm to submit a check.")
        for field in ("client", "prospective_client"):
            record = cleaned_data.get(field)
            if record and firm and record.firm_id != firm.pk:
                self.add_error(field, "Select a record from the selected firm.")
        return cleaned_data

    def save(self, commit=True):
        if not commit:
            raise ValueError("Conflict checks must be created through the service.")
        firm = (
            self.cleaned_data["firm"]
            if self.user.role == Role.SUPER_ADMIN
            else self.user.firm
        )
        return services.create_conflict_check(
            firm=firm,
            subject_name=self.cleaned_data["subject_name"],
            actor=self.user,
            client=self.cleaned_data.get("client"),
            prospective_client=self.cleaned_data.get("prospective_client"),
        )


class ConflictReviewForm(forms.Form):
    decision = forms.ChoiceField(
        choices=(
            (ConflictStatus.CLEAR, ConflictStatus.CLEAR.label),
            (
                ConflictStatus.CONFLICT_CONFIRMED,
                ConflictStatus.CONFLICT_CONFIRMED.label,
            ),
        )
    )
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))
