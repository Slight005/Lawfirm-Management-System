from django.urls import path

from .views import (
    ClientPortalView,
    MatterMessageCreateView,
    MatterMessageListView,
    unread_counts,
)

app_name = "portal"

urlpatterns = [
    path("", ClientPortalView.as_view(), name="home"),
    path("messages/", MatterMessageListView.as_view(), name="messages"),
    path("unread-counts/", unread_counts, name="unread-counts"),
    path(
        "matters/<uuid:matter_id>/messages/new/",
        MatterMessageCreateView.as_view(),
        name="message-create",
    ),
]
