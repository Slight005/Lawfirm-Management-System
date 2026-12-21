from django.core import mail
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from urllib.parse import urlsplit
from unittest.mock import patch

from apps.firms.models import Firm
from apps.auditlog.models import AuditLog
from .models import Role, User
from .permissions import role_required
from .views import _password_setup_url


@role_required(Role.MANAGING_PARTNER)
def managing_partner_only(request):
    return HttpResponse("ok")


class AuthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("wanjiku", password="Str0ng-pass!")

    def test_anonymous_homepage_shows_single_screen_public_hero(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<title>LFMS | Law firm management system</title>", html=False)
        self.assertContains(response, "Run your practice with")
        self.assertContains(response, "clarity</span> and control.")
        self.assertContains(response, "Law firm management system")
        self.assertNotContains(response, "software")
        self.assertContains(response, "Sign in to your workspace")
        self.assertContains(response, reverse("login"))
        self.assertContains(response, "Upcoming hearings")
        self.assertContains(response, "Matter status")
        self.assertContains(response, "Invoice")
        self.assertContains(response, "Documents")
        self.assertContains(response, "Illustrative preview")
        self.assertContains(response, "Role-based access")
        self.assertContains(response, "Firm-scoped data")
        self.assertContains(response, 'data-fallback="/static/images/hero-bg.jpg"')
        self.assertContains(response, "css/landing.css?v=landing-9")
        self.assertContains(response, "js/landing.js?v=landing-9")
        self.assertNotContains(response, "Kenya")
        self.assertNotContains(response, "Kenyan")
        self.assertNotContains(response, "KES")
        self.assertNotContains(response, "Africa/Nairobi")
        self.assertNotContains(response, 'id="platform"')
        self.assertNotContains(response, 'id="how-it-works"')
        self.assertNotContains(response, "Explore the platform")
        self.assertNotContains(response, "data-menu-toggle")
        self.assertNotContains(response, "data-back-to-top")

    def test_authenticated_homepage_shows_role_dashboard(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("dashboard"), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "portal/home.html")
        self.assertContains(response, "My portal")

    def test_login_shows_role_dashboard(self):
        response = self.client.post(
            reverse("login"),
            {"username": "wanjiku", "password": "Str0ng-pass!"},
            follow=True,
        )
        self.assertContains(response, "My portal")
        self.assertTemplateUsed(response, "portal/home.html")

    def test_client_can_log_in_using_email_when_username_is_different(self):
        User.objects.create_user(
            "portal-login-name",
            password="Str0ng-pass!",
            email="client-login@example.test",
            role=Role.CLIENT,
        )

        response = self.client.post(
            reverse("login"),
            {
                "username": "client-login@example.test",
                "password": "Str0ng-pass!",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My portal")

    def test_username_login_is_case_insensitive(self):
        User.objects.create_user(
            "superadmin",
            password="Correct-Password1!",
            role=Role.SUPER_ADMIN,
        )

        response = self.client.post(
            reverse("login"),
            {
                "username": "SuperAdmin",
                "password": "Correct-Password1!",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "System dashboard")

    def test_login_page_renders_accessible_redesigned_form(self):
        response = self.client.post(
            reverse("login"),
            {"username": "unknown-user", "password": "incorrect"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "css/login.css")
        self.assertContains(response, 'name="username"')
        self.assertContains(response, "Email or username")
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'name="next"')
        self.assertContains(response, 'aria-controls="id_password"')
        self.assertContains(response, "correct email or username and password")
        self.assertContains(response, 'aria-live="assertive"')

    @override_settings(APP_BASE_URL="https://lfms.example.test")
    def test_password_setup_links_use_configured_public_base_url(self):
        staff = User.objects.create_user("setup-link-user", password=None)
        request = RequestFactory().get("/")

        setup_url = _password_setup_url(request, staff)

        self.assertTrue(setup_url.startswith("https://lfms.example.test/"))

    def test_logout_needs_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)

    def test_roles(self):
        self.assertEqual(self.user.role, Role.CLIENT)
        self.assertEqual(
            User.objects.create_superuser("root", password="x").role,
            Role.SUPER_ADMIN,
        )

    def test_each_role_gets_its_dashboard(self):
        dashboards = (
            (Role.SUPER_ADMIN, "System dashboard"),
            (Role.MANAGING_PARTNER, "Firm dashboard"),
            (Role.ADVOCATE, "Practice dashboard"),
            (Role.LEGAL_ASSISTANT, "Support dashboard"),
            (Role.SECRETARY, "Front desk dashboard"),
            (Role.ACCOUNTANT, "Finance dashboard"),
            (Role.CLIENT, "My portal"),
        )
        for index, (role, title) in enumerate(dashboards):
            user = User.objects.create_user(
                f"role-user-{index}",
                password="Str0ng-pass!",
                role=role,
            )
            self.client.force_login(user)
            response = self.client.get(reverse("dashboard"), follow=True)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, title)
            self.assertContains(response, user.get_role_display())

    def test_role_decorator_returns_403_for_disallowed_role(self):
        request = RequestFactory().get("/")
        request.user = self.user
        with self.assertRaises(PermissionDenied):
            managing_partner_only(request)

    def test_unauthorized_role_gets_custom_403(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("staff-list"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Access denied", status_code=403)

    def test_not_found_uses_custom_page(self):
        response = self.client.get("/missing-page/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Page not found", status_code=404)


class StaffDirectoryTests(TestCase):
    def test_staff_profiles_are_active_sidebar_item_and_reports_are_first(self):
        firm = Firm.objects.create(name="Navigation Firm")
        partner = User.objects.create_user(
            "navigation-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=firm,
        )
        self.client.force_login(partner)

        response = self.client.get(reverse("staff-list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(response, "Profiles")
        self.assertNotContains(response, ">Dashboard</a>")
        self.assertLess(
            response.content.index(b'href="/reports/"'),
            response.content.index(b'href="/staff/"'),
        )

    def test_advocate_sidebar_hides_pages_the_role_cannot_access(self):
        firm = Firm.objects.create(name="Advocate Navigation Firm")
        advocate = User.objects.create_user(
            "navigation-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=firm,
        )
        self.client.force_login(advocate)

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Prospective clients")
        self.assertNotContains(response, reverse("clients:lead-list"))
        self.assertNotContains(response, reverse("staff-list"))
        self.assertNotContains(response, reverse("conflicts:list"))
        self.assertNotContains(response, reverse("billing:invoice-list"))
        self.assertNotContains(response, reverse("auditlog:list"))
        self.assertContains(response, reverse("clients:client-list"))
        self.assertContains(response, reverse("reports:home"))
        self.assertContains(response, reverse("matters:list"))
        self.assertContains(response, reverse("documents:list"))
        self.assertContains(response, reverse("notifications:list"))
        self.assertContains(response, reverse("research:list"))
        self.assertContains(
            response,
            reverse("scheduling:list", kwargs={"item_type": "APPOINTMENT"}),
        )

    def test_firm_user_cannot_see_another_firms_staff(self):
        firm_a = Firm.objects.create(name="Firm A")
        firm_b = Firm.objects.create(name="Firm B")
        managing_partner = User.objects.create_user(
            "partner-a",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=firm_a,
        )
        User.objects.create_user(
            "staff-a",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=firm_a,
        )
        User.objects.create_user(
            "staff-b",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=firm_b,
        )

        self.client.force_login(managing_partner)
        response = self.client.get(reverse("staff-list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "staff-a")
        self.assertNotContains(response, "staff-b")

    def test_unassigned_managing_partner_sees_no_staff(self):
        managing_partner = User.objects.create_user(
            "unassigned-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
        )
        User.objects.create_user(
            "firm-staff",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=Firm.objects.create(name="Assigned Firm"),
        )

        self.client.force_login(managing_partner)
        response = self.client.get(reverse("staff-list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No staff accounts")
        self.assertNotContains(response, "firm-staff")

    def test_super_admin_can_see_staff_across_firms(self):
        admin = User.objects.create_superuser("system-admin", password="Str0ng-pass!")
        User.objects.create_user(
            "firm-a-staff",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=Firm.objects.create(name="Firm A"),
        )
        User.objects.create_user(
            "firm-b-staff",
            password="Str0ng-pass!",
            role=Role.ACCOUNTANT,
            firm=Firm.objects.create(name="Firm B"),
        )

        self.client.force_login(admin)
        response = self.client.get(reverse("staff-list"))

        self.assertContains(response, "firm-a-staff")
        self.assertContains(response, "firm-b-staff")

    def test_staff_search(self):
        firm = Firm.objects.create(name="Search Firm")
        managing_partner = User.objects.create_user(
            "search-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=firm,
        )
        User.objects.create_user(
            "matching-staff",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=firm,
        )
        User.objects.create_user(
            "other-staff",
            password="Str0ng-pass!",
            role=Role.SECRETARY,
            firm=firm,
        )

        self.client.force_login(managing_partner)
        response = self.client.get(reverse("staff-list"), {"q": "matching"})

        self.assertContains(response, "matching-staff")
        self.assertNotContains(response, "other-staff")


class StaffCreationTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Account Creation Firm")
        self.other_firm = Firm.objects.create(name="Other Firm")
        self.partner = User.objects.create_user(
            "creation-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )
        self.staff_data = {
            "username": "new-advocate",
            "first_name": "Amina",
            "last_name": "Otieno",
            "email": "amina@example.test",
            "phone": "+254700000000",
            "role": Role.ADVOCATE,
        }

    def test_existing_username_is_reported_as_a_form_error(self):
        admin = User.objects.create_superuser("duplicate-check-admin", password="Str0ng-pass!")
        User.objects.create_user(
            "Wamaitha",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("staff-create"),
            {**self.staff_data, "username": "Wamaitha", "firm": self.firm.name},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A user with this username already exists.")
        self.assertEqual(
            User.objects.filter(username__iexact="Wamaitha").count(),
            1,
        )

    def test_username_race_does_not_return_an_integrity_error_page(self):
        admin = User.objects.create_superuser("race-check-admin", password="Str0ng-pass!")
        User.objects.create_user(
            "Wamaitha",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(admin)
        original_filter = User.objects.filter
        username_checks = 0

        def hide_existing_username(*args, **kwargs):
            nonlocal username_checks
            if kwargs.get("username__iexact") == "Wamaitha" and username_checks < 2:
                username_checks += 1
                return User.objects.none()
            return original_filter(*args, **kwargs)

        with patch.object(User.objects, "filter", side_effect=hide_existing_username):
            with patch.object(User, "save", side_effect=IntegrityError("duplicate username")):
                response = self.client.post(
                    reverse("staff-create"),
                    {**self.staff_data, "username": "Wamaitha", "firm": self.firm.name},
                )

        self.assertEqual(response.status_code, 200)
        self.assertIn("username", response.context["form"].errors)
        self.assertContains(response, "A user with this username already exists.")

    def test_partner_creates_firm_scoped_staff_and_password_setup_link(self):
        self.client.force_login(self.partner)
        response = self.client.post(
            reverse("staff-create"),
            {**self.staff_data, "firm": self.firm.name},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Account created")
        staff = User.objects.get(username="new-advocate")
        self.assertContains(response, f"Send link to {staff.email}")
        self.assertEqual(staff.firm, self.firm)
        self.assertEqual(staff.role, Role.ADVOCATE)
        self.assertFalse(staff.has_usable_password())
        audit_event = AuditLog.objects.get(
            actor=self.partner,
            action="STAFF_CREATED",
            object_id=str(staff.pk),
        )
        self.assertEqual(audit_event.firm, self.firm)
        self.assertEqual(audit_event.metadata, {"role": Role.ADVOCATE})

        setup_url = response.context["staff_setup_url"]
        setup_path = urlsplit(setup_url).path
        setup_response = self.client.get(setup_path, follow=True)
        self.assertContains(setup_response, "Set your password")
        password_path = setup_response.request["PATH_INFO"]
        password_response = self.client.post(
            password_path,
            {
                "new_password1": "A-strong-staff-password-2026!",
                "new_password2": "A-strong-staff-password-2026!",
            },
            follow=True,
        )

        self.assertEqual(password_response.status_code, 200)
        staff.refresh_from_db()
        self.assertTrue(staff.has_usable_password())
        self.assertTrue(
            self.client.login(
                username="new-advocate",
                password="A-strong-staff-password-2026!",
            )
        )

        expired_response = self.client.get(setup_path)
        self.assertContains(
            expired_response,
            "This setup link is no longer valid",
        )

    def test_super_admin_can_create_managing_partner_for_selected_firm(self):
        admin = User.objects.create_superuser(
            "staff-system-admin",
            password="Str0ng-pass!",
        )
        self.client.force_login(admin)
        response = self.client.post(
            reverse("staff-create"),
            {
                **self.staff_data,
                "username": "new-managing-partner",
                "role": Role.MANAGING_PARTNER,
                "firm": self.other_firm.name,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        created = User.objects.get(username="new-managing-partner")
        self.assertEqual(created.role, Role.MANAGING_PARTNER)
        self.assertEqual(created.firm, self.other_firm)

    def test_clients_cannot_create_staff(self):
        self.client.force_login(self.partner)
        self.partner.role = Role.CLIENT
        self.partner.save(update_fields=["role"])

        response = self.client.post(
            reverse("staff-create"),
            self.staff_data,
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="new-advocate").exists())

    def test_unassigned_managing_partner_cannot_create_staff(self):
        partner = User.objects.create_user(
            "unassigned-creation-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
        )
        self.client.force_login(partner)

        response = self.client.get(reverse("staff-create"))

        self.assertEqual(response.status_code, 403)

    def test_managing_partner_cannot_assign_restricted_role(self):
        self.client.force_login(self.partner)

        response = self.client.post(
            reverse("staff-create"),
            {**self.staff_data, "role": Role.MANAGING_PARTNER},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select a valid choice")
        self.assertFalse(User.objects.filter(username="new-advocate").exists())

    def test_super_admin_firm_field_accepts_existing_firm_name(self):
        admin = User.objects.create_superuser("firm-input-admin", password="Str0ng-pass!")
        self.client.force_login(admin)

        response = self.client.post(
            reverse("staff-create"),
            {**self.staff_data, "firm": f"  {self.firm.name.lower()}  "},
        )

        self.assertRedirects(response, reverse("staff-list"))
        self.assertEqual(User.objects.get(username="new-advocate").firm, self.firm)

    def test_super_admin_firm_field_creates_unknown_firm_name(self):
        admin = User.objects.create_superuser("unknown-firm-admin", password="Str0ng-pass!")
        self.client.force_login(admin)

        response = self.client.post(
            reverse("staff-create"),
            {**self.staff_data, "firm": "New Firm Name"},
        )

        self.assertRedirects(response, reverse("staff-list"))
        firm = Firm.objects.get(name="New Firm Name")
        self.assertEqual(User.objects.get(username="new-advocate").firm, firm)

    def test_super_admin_can_assign_new_firm_name_when_editing_staff(self):
        admin = User.objects.create_superuser("firm-edit-admin", password="Str0ng-pass!")
        staff = User.objects.create_user(
            "firm-edit-staff",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("staff-edit", kwargs={"pk": staff.pk}),
            {
                **self.staff_data,
                "username": staff.username,
                "firm": "New Edit Firm",
                "is_active": "on",
            },
        )

        self.assertRedirects(response, reverse("staff-list"))
        staff.refresh_from_db()
        self.assertEqual(staff.firm, Firm.objects.get(name="New Edit Firm"))

    def test_staff_phone_rejects_non_phone_characters(self):
        self.client.force_login(self.partner)

        response = self.client.post(
            reverse("staff-create"),
            {**self.staff_data, "phone": "call +254700000000"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid phone number.")
        self.assertFalse(User.objects.filter(username="new-advocate").exists())

    def test_managing_partner_can_edit_and_deactivate_firm_profile(self):
        staff = User.objects.create_user(
            "profile-staff",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(self.partner)
        edit_url = reverse("staff-edit", kwargs={"pk": staff.pk})

        response = self.client.post(
            edit_url,
            {
                "username": staff.username,
                "first_name": "Updated",
                "last_name": "Staff",
                "email": "updated@example.test",
                "phone": "+254700000001",
                "role": Role.LEGAL_ASSISTANT,
                "is_active": "on",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        staff.refresh_from_db()
        self.assertEqual(staff.first_name, "Updated")
        self.assertEqual(staff.role, Role.LEGAL_ASSISTANT)
        self.assertTrue(staff.is_active)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=self.partner,
                action="STAFF_UPDATED",
                object_id=str(staff.pk),
            ).exists()
        )

        response = self.client.post(
            reverse("staff-delete", kwargs={"pk": staff.pk}),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        staff.refresh_from_db()
        self.assertFalse(staff.is_active)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=self.partner,
                action="STAFF_DEACTIVATED",
                object_id=str(staff.pk),
            ).exists()
        )

    def test_managing_partner_cannot_edit_or_deactivate_another_firms_profile(self):
        other_staff = User.objects.create_user(
            "other-profile-staff",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.other_firm,
        )
        self.client.force_login(self.partner)

        edit_response = self.client.get(
            reverse("staff-edit", kwargs={"pk": other_staff.pk})
        )
        delete_response = self.client.post(
            reverse("staff-delete", kwargs={"pk": other_staff.pk})
        )

        self.assertEqual(edit_response.status_code, 404)
        self.assertEqual(delete_response.status_code, 404)
        other_staff.refresh_from_db()
        self.assertTrue(other_staff.is_active)

    def test_partner_can_regenerate_a_setup_link_for_firm_staff(self):
        staff = User.objects.create_user(
            "pending-staff",
            password=None,
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(self.partner)

        response = self.client.post(
            reverse("staff-password-setup-link", kwargs={"pk": staff.pk}),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Generate setup/reset link")
        self.assertIn("staff/set-password/", response.context["staff_setup_url"])
        self.assertTrue(
            AuditLog.objects.filter(
                actor=self.partner,
                firm=self.firm,
                action="STAFF_PASSWORD_SETUP_LINK_ISSUED",
                object_id=str(staff.pk),
            ).exists()
        )

    def test_partner_cannot_issue_setup_link_for_another_firm(self):
        staff = User.objects.create_user(
            "other-firm-staff",
            password=None,
            role=Role.ADVOCATE,
            firm=self.other_firm,
        )
        self.client.force_login(self.partner)

        response = self.client.post(
            reverse("staff-password-setup-link", kwargs={"pk": staff.pk}),
        )

        self.assertEqual(response.status_code, 404)

        email_response = self.client.post(
            reverse("staff-password-setup-email", kwargs={"pk": staff.pk}),
        )

        self.assertEqual(email_response.status_code, 404)

    def test_partner_can_email_password_setup_link_to_staff_email(self):
        staff = User.objects.create_user(
            "email-setup-staff",
            password=None,
            email="staff@example.test",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(self.partner)

        response = self.client.post(
            reverse("staff-password-setup-email", kwargs={"pk": staff.pk}),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [staff.email])
        self.assertIn("staff/set-password/", mail.outbox[0].body)
        self.assertContains(response, "Email setup/reset link")
        self.assertContains(response, f"Password setup email sent to {staff.email}")
        self.assertTrue(
            AuditLog.objects.filter(
                actor=self.partner,
                firm=self.firm,
                action="STAFF_PASSWORD_SETUP_EMAIL_SENT",
                object_id=str(staff.pk),
            ).exists()
        )

    def test_password_setup_email_requires_staff_email_address(self):
        staff = User.objects.create_user(
            "no-email-staff",
            password=None,
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(self.partner)

        response = self.client.post(
            reverse("staff-password-setup-email", kwargs={"pk": staff.pk}),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox, [])
        self.assertContains(response, "This staff member has no email address on file.")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_PROVIDER="smtp",
        EMAIL_HOST="127.0.0.1",
        EMAIL_PORT=1,
        EMAIL_HOST_USER="",
        EMAIL_HOST_PASSWORD="",
        EMAIL_TIMEOUT=1,
    )
    def test_password_setup_email_failure_is_reported(self):
        staff = User.objects.create_user(
            "email-failure-staff",
            password=None,
            email="staff@example.test",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(self.partner)

        response = self.client.post(
            reverse("staff-password-setup-email", kwargs={"pk": staff.pk}),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Email is not configured")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_PROVIDER="resend",
        EMAIL_HOST_PASSWORD="",
    )
    def test_resend_setup_email_requires_api_key(self):
        staff = User.objects.create_user(
            "resend-missing-key",
            password=None,
            email="staff@example.test",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(self.partner)

        response = self.client.post(
            reverse("staff-password-setup-email", kwargs={"pk": staff.pk}),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "RESEND_API_KEY is missing")
        self.assertEqual(mail.outbox, [])
