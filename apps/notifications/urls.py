from django.urls import path

from .views import NotificationListView, mark_read

app_name = "notifications"

urlpatterns = [
    path("", NotificationListView.as_view(), name="list"),
    path("<uuid:pk>/read/", mark_read, name="read"),
]
