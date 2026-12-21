from django.urls import path

from .views import (
    HearingUpdateView,
    ScheduleCreateView,
    ScheduleListView,
    cancel_hearing,
    complete,
    delete_hearing,
)

app_name = "scheduling"

urlpatterns = [
    path("new/<str:item_type>/", ScheduleCreateView.as_view(), name="create"),
    path("<str:item_type>/", ScheduleListView.as_view(), name="list"),
    path("items/<uuid:pk>/edit/", HearingUpdateView.as_view(), name="hearing-update"),
    path("items/<uuid:pk>/complete/", complete, name="complete"),
    path("items/<uuid:pk>/cancel/", cancel_hearing, name="hearing-cancel"),
    path("items/<uuid:pk>/delete/", delete_hearing, name="hearing-delete"),
]
