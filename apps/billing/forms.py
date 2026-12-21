from django import forms

from apps.accounts.models import Role
from apps.clients.models import Client
from apps.firms.models import Firm
from apps.matters.models import Matter

from . import services


class InvoiceForm(forms.Form):
    firm = forms.ModelChoiceField(queryset=Firm.objects.all(), required=False)
    client = forms.ModelChoiceField(queryset=Client.objects.none())
    matter = forms.ModelChoiceField(queryset=Matter.objects.none(), required=False)
    description = forms.CharField(max_length=240)
    total = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0.01)
    issued_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    due_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if user.role == Role.SUPER_ADMIN:
            self.fields["client"].queryset = Client.objects.all()
            self.fields["matter"].queryset = Matter.objects.all()
        else:
            self.fields.pop("firm")
            self.fields["client"].queryset = Client.objects.filter(firm_id=user.firm_id)
            self.fields["matter"].queryset = Matter.objects.filter(firm_id=user.firm_id)

    def clean(self):
        cleaned_data = super().clean()
        firm = cleaned_data.get("firm") if self.user.role == Role.SUPER_ADMIN else self.user.firm
        for field in ("client", "matter"):
            value = cleaned_data.get(field)
            if value and firm and value.firm_id != firm.pk:
                self.add_error(field, "Select a record from the invoice's firm.")
        if cleaned_data.get("matter") and cleaned_data.get("client") and cleaned_data["matter"].client_id != cleaned_data["client"].pk:
            self.add_error("matter", "The matter must belong to the selected client.")
        if cleaned_data.get("issued_on") and cleaned_data.get("due_on") and cleaned_data["due_on"] < cleaned_data["issued_on"]:
            self.add_error("due_on", "The due date cannot be before the issue date.")
        return cleaned_data

    def save(self):
        return services.create_invoice(
            actor=self.user,
            firm=self.cleaned_data["firm"] if self.user.role == Role.SUPER_ADMIN else self.user.firm,
            client=self.cleaned_data["client"],
            matter=self.cleaned_data.get("matter"),
            description=self.cleaned_data["description"],
            total=self.cleaned_data["total"],
            issued_on=self.cleaned_data["issued_on"],
            due_on=self.cleaned_data["due_on"],
        )


class PaymentForm(forms.Form):
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0.01)
    paid_at = forms.DateTimeField(
        required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )
    method_reference = forms.CharField(max_length=100, required=False)
    notes = forms.CharField(max_length=240, required=False)


class ExpenseForm(forms.Form):
    firm = forms.ModelChoiceField(queryset=Firm.objects.all(), required=False)
    matter = forms.ModelChoiceField(queryset=Matter.objects.none(), required=False)
    description = forms.CharField(max_length=240)
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0.01)
    incurred_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if user.role == Role.SUPER_ADMIN:
            self.fields["matter"].queryset = Matter.objects.all()
        else:
            self.fields.pop("firm")
            self.fields["matter"].queryset = Matter.objects.filter(firm_id=user.firm_id)

    def clean(self):
        cleaned_data = super().clean()
        firm = cleaned_data.get("firm") if self.user.role == Role.SUPER_ADMIN else self.user.firm
        matter = cleaned_data.get("matter")
        if matter and firm and matter.firm_id != firm.pk:
            self.add_error("matter", "Select a matter from this firm.")
        return cleaned_data

    def save(self):
        return services.record_expense(
            actor=self.user,
            firm=self.cleaned_data["firm"] if self.user.role == Role.SUPER_ADMIN else self.user.firm,
            matter=self.cleaned_data.get("matter"),
            description=self.cleaned_data["description"],
            amount=self.cleaned_data["amount"],
            incurred_on=self.cleaned_data["incurred_on"],
        )
