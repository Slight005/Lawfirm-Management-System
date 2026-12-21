from django import forms

from apps.matters.models import Matter

from . import services
from .models import DocumentVisibility


class DocumentUploadForm(forms.Form):
    matter = forms.ModelChoiceField(queryset=Matter.objects.none())
    title = forms.CharField(max_length=200)
    visibility = forms.ChoiceField(choices=DocumentVisibility.choices)
    file = forms.FileField()
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        matters = Matter.objects.for_user(user)
        self.fields["matter"].queryset = matters.select_related("firm", "client")

    def save(self):
        return services.create_document(
            actor=self.user,
            matter=self.cleaned_data["matter"],
            title=self.cleaned_data["title"],
            visibility=self.cleaned_data["visibility"],
            uploaded_file=self.cleaned_data["file"],
            notes=self.cleaned_data["notes"],
        )

    def clean_file(self):
        services.validate_upload(self.cleaned_data["file"])
        return self.cleaned_data["file"]


class DocumentVersionForm(forms.Form):
    file = forms.FileField()
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, document, user, **kwargs):
        self.document = document
        self.user = user
        super().__init__(*args, **kwargs)

    def save(self):
        return services.add_document_version(
            document_id=self.document.pk,
            actor=self.user,
            uploaded_file=self.cleaned_data["file"],
            notes=self.cleaned_data["notes"],
        )

    def clean_file(self):
        services.validate_upload(self.cleaned_data["file"])
        return self.cleaned_data["file"]


class PersonalDocumentUploadForm(forms.Form):
    title = forms.CharField(max_length=200)
    file = forms.FileField()

    def __init__(self, *args, owner, **kwargs):
        self.owner = owner
        super().__init__(*args, **kwargs)

    def save(self):
        return services.create_personal_document(
            owner=self.owner,
            title=self.cleaned_data["title"],
            uploaded_file=self.cleaned_data["file"],
        )

    def clean_file(self):
        services.validate_upload(self.cleaned_data["file"])
        return self.cleaned_data["file"]


class PersonalDocumentRenameForm(forms.Form):
    title = forms.CharField(max_length=200)
