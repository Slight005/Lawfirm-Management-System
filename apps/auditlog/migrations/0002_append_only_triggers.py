from django.db import migrations


TABLE = "auditlog_auditlog"


def create_guards(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    table = schema_editor.quote_name(TABLE)
    if vendor == "sqlite":
        schema_editor.execute(
            f"CREATE TRIGGER auditlog_no_update BEFORE UPDATE ON {table} "
            "BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END"
        )
        schema_editor.execute(
            f"CREATE TRIGGER auditlog_no_delete BEFORE DELETE ON {table} "
            "BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END"
        )
    elif vendor == "postgresql":
        schema_editor.execute(
            "CREATE FUNCTION auditlog_reject_mutation() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN "
            "RAISE EXCEPTION 'audit log is append-only'; END; $$"
        )
        schema_editor.execute(
            f"CREATE TRIGGER auditlog_no_update BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION auditlog_reject_mutation()"
        )
        schema_editor.execute(
            f"CREATE TRIGGER auditlog_no_delete BEFORE DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION auditlog_reject_mutation()"
        )


def drop_guards(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    table = schema_editor.quote_name(TABLE)
    if vendor == "sqlite":
        schema_editor.execute("DROP TRIGGER IF EXISTS auditlog_no_update")
        schema_editor.execute("DROP TRIGGER IF EXISTS auditlog_no_delete")
    elif vendor == "postgresql":
        schema_editor.execute(f"DROP TRIGGER IF EXISTS auditlog_no_update ON {table}")
        schema_editor.execute(f"DROP TRIGGER IF EXISTS auditlog_no_delete ON {table}")
        schema_editor.execute("DROP FUNCTION IF EXISTS auditlog_reject_mutation()")


class Migration(migrations.Migration):
    dependencies = [("auditlog", "0001_initial")]

    operations = [migrations.RunPython(create_guards, drop_guards)]
