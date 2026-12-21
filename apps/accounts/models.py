import uuid
from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models

class Role(models.TextChoices):
    SUPER_ADMIN = "SUPER_ADMIN", "Super Administrator"
    MANAGING_PARTNER = "MANAGING_PARTNER", "Managing Partner"
    ADVOCATE = "ADVOCATE", "Advocate"
    LEGAL_ASSISTANT = "LEGAL_ASSISTANT", "Legal Assistant"
    SECRETARY = "SECRETARY", "Secretary / Receptionist"
    ACCOUNTANT = "ACCOUNTANT", "Accountant"
    CLIENT = "CLIENT", "Client"


class UserQuerySet(models.QuerySet):
    def for_user(self, user):
        if not getattr(user, "is_authenticated", False):
            return self.none()
        if user.role == Role.SUPER_ADMIN:
            return self
        if not user.firm_id:
            return self.none()
        return self.filter(firm_id=user.firm_id)


class Manager(UserManager.from_queryset(UserQuerySet)):
    def create_superuser(self, username, email=None, password=None, **extra):
        extra.setdefault("role", Role.SUPER_ADMIN)
        return super().create_superuser(username, email, password, **extra)

class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CLIENT)
    firm = models.ForeignKey("firms.Firm", null=True, blank=True, on_delete=models.PROTECT, related_name="users")
    phone = models.CharField(max_length=20, blank=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True)
    objects = Manager()
