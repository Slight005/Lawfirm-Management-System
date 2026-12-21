from django.db import models
from apps.core.models import BaseModel

class Firm(BaseModel):
    name = models.CharField(max_length=200, unique=True)
    currency = models.CharField(max_length=3, default="KES")
    timezone = models.CharField(max_length=50, default="Africa/Nairobi")

    def __str__(self):
        return self.name
