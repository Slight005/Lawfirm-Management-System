from django.urls import path

from .views import (
    ConflictCheckCreateView,
    ConflictCheckDetailView,
    ConflictCheckListView,
    options,
    review,
)

app_name = "conflicts"

urlpatterns = [
    path("", ConflictCheckListView.as_view(), name="list"),
    path("new/", ConflictCheckCreateView.as_view(), name="create"),
    path("options/", options, name="options"),
    path("<uuid:pk>/", ConflictCheckDetailView.as_view(), name="detail"),
    path("<uuid:pk>/review/", review, name="review"),
]
