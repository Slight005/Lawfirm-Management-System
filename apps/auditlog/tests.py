from django.core.exceptions import ValidationError
from django.db import DatabaseError, connection, transaction
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.clients.models import Client, ClientType
from apps.clients.services import save_client
from apps.firms.models import Firm

from .models import AuditLog
from .services import record_audit_event


class AuditLogTests(TestCase):
    def setUp(self):
        self.firm = Firm.objects.create(name="Audit Firm")
        self.manager = User.objects.create_user(
            "audit-partner",
            password="Str0ng-pass!",
            role=Role.MANAGING_PARTNER,
            firm=self.firm,
        )

    def test_audit_entries_are_append_only_at_model_and_database_layers(self):
        event = record_audit_event(
            actor=self.manager,
            firm=self.firm,
            action="matter.created",
            object_type="Matter",
            object_id="matter-1",
            metadata={"reference": "MT-2026-0001"},
        )
        with self.assertRaises(ValidationError):
            AuditLog.objects.filter(pk=event.pk).update(action="changed")
        with self.assertRaises(ValidationError):
            event.delete()
        table = connection.ops.quote_name(AuditLog._meta.db_table)
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"UPDATE {table} SET action = %s WHERE id = %s",
                        ["changed", event.pk],
                    )
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"DELETE FROM {table} WHERE id = %s",
                        [event.pk],
                    )
        event.refresh_from_db()
        self.assertEqual(event.action, "matter.created")

    def test_audit_log_is_firm_scoped_and_role_restricted(self):
        record_audit_event(
            actor=self.manager,
            firm=self.firm,
            action="client.created",
            object_type="Client",
            object_id="client-1",
        )
        self.client.force_login(self.manager)
        response = self.client.get(reverse("auditlog:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "client.created")
        advocate = User.objects.create_user(
            "audit-advocate",
            password="Str0ng-pass!",
            role=Role.ADVOCATE,
            firm=self.firm,
        )
        self.client.force_login(advocate)
        self.assertEqual(self.client.get(reverse("auditlog:list")).status_code, 403)

    def test_client_service_records_audit_without_private_field_values(self):
        client = save_client(
            Client(
                firm=self.firm,
                name="Audited client",
                client_type=ClientType.INDIVIDUAL,
                id_or_registration_number="PRIVATE-ID",
            ),
            actor=self.manager,
        )
        event = AuditLog.objects.get(object_type="Client", object_id=str(client.pk))
        self.assertEqual(event.action, "client.created")
        self.assertEqual(event.metadata, {"reference": client.reference_code})
        self.assertNotIn("PRIVATE-ID", str(event.metadata))
