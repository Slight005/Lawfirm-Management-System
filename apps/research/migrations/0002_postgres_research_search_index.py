from django.db import migrations


INDEX_NAME = "research_entry_fts_idx"
TABLE_NAME = "research_researchentry"


def create_search_index(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    table = schema_editor.quote_name(TABLE_NAME)
    index = schema_editor.quote_name(INDEX_NAME)
    schema_editor.execute(
        f"CREATE INDEX {index} ON {table} USING GIN "
        "(to_tsvector('english', "
        "coalesce(title, '') || ' ' || coalesce(topic, '') || ' ' || "
        "coalesce(jurisdiction, '') || ' ' || coalesce(citation, '') || ' ' || "
        "coalesce(source_name, '') || ' ' || coalesce(content, '')))"
    )


def drop_search_index(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        f"DROP INDEX IF EXISTS {schema_editor.quote_name(INDEX_NAME)}"
    )


class Migration(migrations.Migration):
    dependencies = [("research", "0001_initial")]

    operations = [
        migrations.RunPython(create_search_index, drop_search_index),
    ]
