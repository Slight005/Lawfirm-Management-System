from django.db import migrations


def seed_templates(apps, schema_editor):
    TemplateItem = apps.get_model("matters", "ChecklistTemplateItem")
    general = [
        "National ID or passport copy",
        "KRA PIN certificate",
        "Passport-size photographs",
        "Proof of residential address",
        "Written statement of the issue",
        "Relevant agreements or contracts",
        "Receipts and proof of payments",
        "Correspondence (emails, letters, WhatsApp messages)",
        "Names and contacts of witnesses",
    ]
    category_items = {
        "LAND_PROPERTY": ["Title deed", "Land search", "Survey maps", "Sale agreement"],
        "FAMILY_DIVORCE": ["Marriage certificate", "Children's birth certificates", "Property records"],
        "CRIMINAL_DEFENCE": ["Police abstract", "Charge sheet", "Bail documents", "Witness information"],
        "EMPLOYMENT": ["Employment contract", "Payslips", "Termination letter"],
        "DEBT_RECOVERY": ["Loan agreements", "Invoices", "Payment records", "Demand letters"],
        "SUCCESSION": ["Death certificate", "Will", "Beneficiaries' IDs", "Title deeds"],
        "BUSINESS_CORPORATE": [
            "Certificate of incorporation",
            "CR12",
            "Contracts",
            "Financial statements",
        ],
        "ACCIDENT_CLAIMS": [
            "Police abstract",
            "Medical reports",
            "Insurance documents",
            "Receipts",
        ],
    }
    sort_order = 0
    for name in general:
        TemplateItem.objects.get_or_create(category="", name=name, defaults={"sort_order": sort_order, "active": True})
        sort_order += 1
    for category, names in category_items.items():
        for name in names:
            TemplateItem.objects.get_or_create(
                category=category,
                name=name,
                defaults={"sort_order": sort_order, "active": True},
            )
            sort_order += 1


def remove_templates(apps, schema_editor):
    apps.get_model("matters", "ChecklistTemplateItem").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("matters", "0002_matter_case_description_matter_category_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_templates, remove_templates),
    ]
