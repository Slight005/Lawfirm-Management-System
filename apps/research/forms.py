from django import forms
from django.core.exceptions import ValidationError

from apps.accounts.models import Role
from apps.firms.models import Firm

from .services import create_research_entry


class ResearchEntryForm(forms.Form):
    firm = forms.ModelChoiceField(queryset=Firm.objects.all(), required=False)
    title = forms.CharField(max_length=240)
    topic = forms.CharField(max_length=120, required=False)
    jurisdiction = forms.CharField(max_length=100, required=False)
    citation = forms.CharField(max_length=240, required=False)
    source_name = forms.CharField(max_length=200, required=False)
    source_url = forms.URLField(required=False)
    content = forms.CharField(widget=forms.Textarea(attrs={"rows": 8}))

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if user.role != Role.SUPER_ADMIN:
            self.fields.pop("firm")

    def clean(self):
        cleaned_data = super().clean()
        firm = (
            cleaned_data.get("firm")
            if self.user.role == Role.SUPER_ADMIN
            else self.user.firm
        )
        if firm is None:
            raise ValidationError("Your account must be associated with a firm.")
        return cleaned_data

    def save(self):
        return create_research_entry(
            actor=self.user,
            firm=self.cleaned_data["firm"] if self.user.role == Role.SUPER_ADMIN else self.user.firm,
            title=self.cleaned_data["title"],
            topic=self.cleaned_data.get("topic", ""),
            jurisdiction=self.cleaned_data.get("jurisdiction", ""),
            citation=self.cleaned_data.get("citation", ""),
            source_name=self.cleaned_data.get("source_name", ""),
            source_url=self.cleaned_data.get("source_url", ""),
            content=self.cleaned_data["content"],
        )
