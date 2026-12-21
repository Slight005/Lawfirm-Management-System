from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User

@admin.register(User)
class LFMSUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "firm", "is_active")
    fieldsets = UserAdmin.fieldsets + (("Firm access", {"fields": ("role", "firm", "phone", "avatar")}),)
