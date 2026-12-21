from django import forms

from apps.accounts.models import Role

from . import services
from .models import MatterMessage, MessageVisibility
from .selectors import messages_for_user


class MatterMessageForm(forms.Form):
    body = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}))
    visibility = forms.ChoiceField(choices=MessageVisibility.choices)
    reply_to = forms.ModelChoiceField(
        queryset=MatterMessage.objects.none(),
        required=False,
        widget=forms.HiddenInput,
    )

    def __init__(self, *args, user, matter, **kwargs):
        self.user = user
        self.matter = matter
        super().__init__(*args, **kwargs)
        self.fields["reply_to"].queryset = messages_for_user(user).filter(
            matter=matter,
            visibility=MessageVisibility.CLIENT_VISIBLE,
        )
        if user.role == Role.CLIENT:
            self.fields.pop("visibility")

    def save(self):
        return services.create_message(
            actor=self.user,
            matter=self.matter,
            body=self.cleaned_data["body"],
            visibility=self.cleaned_data.get(
                "visibility",
                MessageVisibility.CLIENT_VISIBLE,
            ),
            reply_to=self.cleaned_data.get("reply_to"),
        )
