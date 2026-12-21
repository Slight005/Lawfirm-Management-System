from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import BaseModel


class MessageVisibility(models.TextChoices):
    INTERNAL = "INTERNAL", "Internal"
    CLIENT_VISIBLE = "CLIENT_VISIBLE", "Client visible"


class MatterMessage(BaseModel):
    firm = models.ForeignKey(
        "firms.Firm",
        on_delete=models.PROTECT,
        related_name="matter_messages",
    )
    matter = models.ForeignKey(
        "matters.Matter",
        on_delete=models.PROTECT,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="matter_messages",
    )
    reply_to = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="replies",
    )
    body = models.TextField()
    visibility = models.CharField(
        max_length=20,
        choices=MessageVisibility.choices,
        default=MessageVisibility.INTERNAL,
    )

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(
                fields=("matter", "visibility", "created_at"),
                name="portal_msg_matter_vis",
            )
        ]

    def clean(self):
        super().clean()
        if self.matter_id and self.matter.firm_id != self.firm_id:
            raise ValidationError({"matter": "The matter must belong to this firm."})
        if self.reply_to_id:
            if self.reply_to.matter_id != self.matter_id:
                raise ValidationError(
                    {"reply_to": "Replies must stay within the same matter."}
                )
            if self.reply_to.reply_to_id:
                raise ValidationError(
                    {"reply_to": "Reply to the original message in the conversation."}
                )
            if self.reply_to.visibility != self.visibility:
                raise ValidationError(
                    {"reply_to": "Replies must use the conversation's visibility."}
                )
        if not self.body.strip():
            raise ValidationError({"body": "Message text is required."})
        if (
            self.sender_id
            and self.sender.role == "CLIENT"
            and self.visibility != MessageVisibility.CLIENT_VISIBLE
        ):
            raise ValidationError("Clients can only create client-visible messages.")

    def __str__(self):
        return f"{self.matter.reference_code} message by {self.sender}"


class MatterMessageRead(models.Model):
    message = models.ForeignKey(
        MatterMessage,
        on_delete=models.CASCADE,
        related_name="read_receipts",
    )
    reader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="matter_message_reads",
    )
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("message", "reader"),
                name="portal_message_read_once",
            )
        ]
