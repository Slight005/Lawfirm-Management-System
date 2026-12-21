from django import forms

from apps.accounts.models import Role, User
from apps.firms.models import Firm
from apps.matters.models import Matter, MatterStatus

from . import services
from .models import ScheduleCategory


class ClientMatterChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, matter):
        return f"{matter.client.name} - {matter.reference_code}: {matter.title}"


class ScheduleItemForm(forms.Form):
    firm = forms.ModelChoiceField(queryset=Firm.objects.all(), required=False)
    matter = ClientMatterChoiceField(queryset=Matter.objects.none(), required=False)
    title = forms.CharField(max_length=200)
    scheduled_for = forms.DateTimeField(
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        )
    )
    location = forms.CharField(max_length=200, required=False)
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))
    assigned_to = forms.ModelChoiceField(queryset=User.objects.none(), required=False)

    def __init__(self, *args, user, item_type, instance=None, **kwargs):
        self.user = user
        self.item_type = item_type
        self.instance = instance
        super().__init__(*args, **kwargs)
        if instance:
            self.initial.update(
                {
                    "matter": instance.matter_id,
                    "title": instance.title,
                    "scheduled_for": instance.scheduled_for,
                    "location": instance.location,
                    "notes": instance.notes,
                }
            )
        self.fields["firm"].required = user.role == Role.SUPER_ADMIN
        if user.role != Role.SUPER_ADMIN:
            self.fields.pop("firm")
        if item_type not in (
            ScheduleCategory.HEARING,
            ScheduleCategory.COURT_DEADLINE,
            ScheduleCategory.APPOINTMENT,
        ):
            self.fields.pop("matter")
        elif item_type == ScheduleCategory.APPOINTMENT:
            self.fields["matter"].label = "Client / matter"
            self.fields["matter"].required = True
        if item_type == ScheduleCategory.APPOINTMENT:
            self.fields["assigned_to"].label = "Assigned advocate"
            self.fields["assigned_to"].required = True
            assignees = User.objects.filter(is_active=True, role=Role.ADVOCATE)
            if user.role != Role.SUPER_ADMIN:
                assignees = assignees.filter(firm_id=user.firm_id)
            if user.role == Role.ADVOCATE:
                assignees = assignees.filter(pk=user.pk)
                self.initial["assigned_to"] = user.pk
            self.fields["assigned_to"].queryset = assignees.order_by(
                "last_name", "first_name", "username"
            )
        elif item_type == ScheduleCategory.TASK:
            self.fields["assigned_to"].required = True
            assignees = User.objects.filter(is_active=True).exclude(role=Role.CLIENT)
            if user.role not in (Role.SUPER_ADMIN, Role.MANAGING_PARTNER):
                assignees = assignees.filter(pk=user.pk)
            elif user.firm_id:
                assignees = assignees.filter(firm_id=user.firm_id)
            self.fields["assigned_to"].queryset = assignees.order_by(
                "last_name", "first_name", "username"
            )
        else:
            self.fields.pop("assigned_to")

        matter_queryset = Matter.objects.filter(status=MatterStatus.OPEN)
        if user.role != Role.SUPER_ADMIN:
            matter_queryset = Matter.objects.for_user(user).filter(status=MatterStatus.OPEN)
        if "matter" in self.fields:
            self.fields["matter"].queryset = matter_queryset.select_related(
                "firm", "client"
            )

    def clean(self):
        cleaned_data = super().clean()
        firm = (
            cleaned_data.get("firm")
            if self.user.role == Role.SUPER_ADMIN
            else self.user.firm
        )
        if firm is None:
            self.add_error(None, "Your account must be associated with a firm to schedule items.")
        matter = cleaned_data.get("matter")
        assignee = cleaned_data.get("assigned_to")
        if matter and firm and matter.firm_id != firm.pk:
            self.add_error("matter", "Select an open matter in this firm.")
        if assignee and firm and assignee.firm_id != firm.pk:
            self.add_error("assigned_to", "Select an active staff member in this firm.")
        if (
            self.item_type == ScheduleCategory.APPOINTMENT
            and assignee
            and matter
            and not Matter.objects.for_user(assignee).filter(pk=matter.pk).exists()
        ):
            self.add_error(
                "assigned_to",
                "Select an advocate assigned to this matter.",
            )
        return cleaned_data

    def save(self):
        firm = (
            self.cleaned_data["firm"]
            if self.user.role == Role.SUPER_ADMIN
            else self.user.firm
        )
        values = {
            "actor": self.user,
            "matter": self.cleaned_data.get("matter"),
            "title": self.cleaned_data["title"],
            "scheduled_for": self.cleaned_data["scheduled_for"],
            "location": self.cleaned_data.get("location", ""),
            "notes": self.cleaned_data.get("notes", ""),
        }
        if self.instance:
            return services.update_schedule_item(item_id=self.instance.pk, **values)
        return services.create_schedule_item(
            firm=firm,
            item_type=self.item_type,
            assigned_to=self.cleaned_data.get("assigned_to"),
            **values,
        )
