from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.firms.models import Firm

from .models import ResearchEntry
from .selectors import research_for_user
from .services import create_research_entry, get_ai_adapter


class ResearchLibraryTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Research Firm")
        self.manager = User.objects.create_user(
            "research-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )

    def test_postgres_search_selector_has_sqlite_fallback_and_firm_scope(self):
        first = create_research_entry(
            actor=self.manager,
            firm=self.firm,
            title="Land registration notes",
            topic="Property",
            jurisdiction="Kenya",
            citation="Verified note 1",
            content="A saved research note about title registration.",
        )
        other_firm = Firm.objects.create(name="Other Research Firm")
        other_manager = User.objects.create_user(
            "other-research-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=other_firm,
        )
        create_research_entry(
            actor=other_manager,
            firm=other_firm,
            title="Other private research",
            content="Not in the current firm.",
        )
        self.assertEqual(list(research_for_user(self.manager, "registration")), [first])
        self.client.force_login(self.manager)
        response = self.client.get(reverse("research:list"), {"q": "registration"})
        self.assertContains(response, first.title)
        self.assertNotContains(response, "Other private research")

    def test_research_access_is_role_restricted_and_entries_are_real_records(self):
        client_user = User.objects.create_user(
            "research-client",
            password="Str0ng-pass!",
            role=Role.CLIENT,
            firm=self.firm,
        )
        self.client.force_login(client_user)
        self.assertEqual(self.client.get(reverse("research:list")).status_code, 403)
        self.client.force_login(self.manager)
        self.client.post(
            reverse("research:create"),
            {
                "title": "User-supplied source",
                "topic": "Procedure",
                "jurisdiction": "Kenya",
                "citation": "Verified source reference",
                "source_name": "Official source",
                "source_url": "",
                "content": "Notes checked by the user.",
            },
        )
        self.assertTrue(ResearchEntry.objects.filter(title="User-supplied source").exists())

    def test_ai_adapter_is_optional_without_a_provider(self):
        adapter = get_ai_adapter()
        self.assertFalse(adapter.available)
        self.assertIsNone(adapter.answer("A research question"))
