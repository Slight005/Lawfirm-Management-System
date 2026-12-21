from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.accounts.models import Role
from apps.auditlog.services import record_audit_event

from .models import ResearchEntry
from .selectors import RESEARCH_ROLES


class OptionalAIAdapter:
    def __init__(self, provider=None):
        self.provider = provider

    @property
    def available(self):
        return self.provider is not None

    def answer(self, prompt):
        if self.provider is None:
            return None
        return self.provider(prompt)


def get_ai_adapter():
    provider = getattr(settings, "LFMS_RESEARCH_AI_PROVIDER", None)
    return OptionalAIAdapter(provider=provider)


@transaction.atomic
def create_research_entry(*, actor, firm, title, content, **fields):
    if actor.role not in RESEARCH_ROLES:
        raise PermissionDenied
    if firm is None:
        raise PermissionDenied
    if actor.role != Role.SUPER_ADMIN and (
        not actor.firm_id or actor.firm_id != firm.pk
    ):
        raise PermissionDenied
    entry = ResearchEntry(
        firm=firm,
        title=title.strip(),
        content=content.strip(),
        added_by=actor,
        **fields,
    )
    entry.full_clean()
    entry.save()
    record_audit_event(
        actor=actor,
        firm=firm,
        action="research_entry.created",
        object_type="ResearchEntry",
        object_id=entry.pk,
        metadata={"title": entry.title},
    )
    return entry
