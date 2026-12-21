from django.urls import path

from .views import ResearchCreateView, ResearchListView

app_name = "research"

urlpatterns = [
    path("", ResearchListView.as_view(), name="list"),
    path("new/", ResearchCreateView.as_view(), name="create"),
]
