from django.db import connection
from django.db.models import Q

from apps.accounts.models import Role

from .models import ResearchEntry


RESEARCH_ROLES = (Role.SUPER_ADMIN, Role.MANAGING_PARTNER, Role.ADVOCATE, Role.LEGAL_ASSISTANT)


def research_for_user(user, query=""):
    queryset = ResearchEntry.objects.all()
    if not getattr(user, "is_authenticated", False) or user.role not in RESEARCH_ROLES:
        return queryset.none()
    if user.role != Role.SUPER_ADMIN:
        if not user.firm_id:
            return queryset.none()
        queryset = queryset.filter(firm_id=user.firm_id)
    query = (query or "").strip()
    if not query:
        return queryset
    if connection.vendor == "postgresql":
        from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector

        vector = SearchVector(
            "title",
            "topic",
            "jurisdiction",
            "citation",
            "source_name",
            "content",
            config="english",
        )
        search_query = SearchQuery(query, search_type="websearch", config="english")
        return (
            queryset.annotate(search=vector)
            .filter(search=search_query)
            .annotate(rank=SearchRank(vector, search_query))
            .order_by("-rank", "title")
        )
    return queryset.filter(
        Q(title__icontains=query)
        | Q(topic__icontains=query)
        | Q(jurisdiction__icontains=query)
        | Q(citation__icontains=query)
        | Q(source_name__icontains=query)
        | Q(content__icontains=query)
    )
