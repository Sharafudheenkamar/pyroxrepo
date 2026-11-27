"""Seed the LLDPE reference category (spec section 3C, 2026-11-20).

The original seed (0002) covered seven resins; the FAISS composition
schema needs eight plastic types including LLDPE (linear low-density
polyethylene). Idempotent: re-running never duplicates or deletes
existing rows. Reverse is a no-op (same policy as 0002).
"""
from django.db import migrations

CATEGORIES = [
    (
        "lldpe",
        "LLDPE",
        "Linear low-density polyethylene -- stretch films, bags and "
        "flexible packaging.",
    ),
]


def add_lldpe(apps, schema_editor):
    WasteCategory = apps.get_model("waste", "WasteCategory")
    for slug, name, description in CATEGORIES:
        WasteCategory.objects.get_or_create(
            slug=slug,
            defaults={"name": name, "description": description},
        )


class Migration(migrations.Migration):

    dependencies = [
        ("waste", "0004_wastesubmission"),
    ]

    operations = [
        migrations.RunPython(add_lldpe, migrations.RunPython.noop),
    ]
