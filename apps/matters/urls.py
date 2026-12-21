from django.urls import path

from .views import (
    MatterCreateView,
    MatterDetailView,
    MatterListView,
    approve,
    assign,
    close,
    submit_for_approval,
)

app_name = "matters"

urlpatterns = [
    path("", MatterListView.as_view(), name="list"),
    path("new/", MatterCreateView.as_view(), name="create"),
    path("<uuid:pk>/", MatterDetailView.as_view(), name="detail"),
    path("<uuid:pk>/submit/", submit_for_approval, name="submit"),
    path("<uuid:pk>/approve/", approve, name="approve"),
    path("<uuid:pk>/assign/", assign, name="assign"),
    path("<uuid:pk>/close/", close, name="close"),
]
