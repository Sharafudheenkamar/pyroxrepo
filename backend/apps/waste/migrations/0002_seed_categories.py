"""Seed the reference waste categories.

These are factual polymer/resin reference entries (the seven common
resin identification groups), not model output. The taxonomy remains
admin-editable and Phase 4 may revise it. Reverse is a no-op so that
rolling back never destroys user-managed category data.
"""
from django.db import migrations

CATEGORIES = [
    (
        "pet",
        "PET",
        "Polyethylene terephthalate -- beverage bottles and "
        "transparent packaging.",
    ),
    (
        "hdpe",
        "HDPE",
        "High-density polyethylene -- rigid bottles, jugs and "
        "containers.",
    ),
    (
        "pvc",
        "PVC",
        "Polyvinyl chloride -- pipes, profiles and some flexible "
        "packaging.",
    ),
    (
        "ldpe",
        "LDPE",
        "Low-density polyethylene -- films, bags and flexible "
        "packaging.",
    ),
    (
        "pp",
        "PP",
        "Polypropylene -- caps, crates, tubs and woven sacks.",
    ),
    (
        "ps",
        "PS",
        "Polystyrene -- foam trays, cups and rigid disposable items.",
    ),
    (
        "other",
        "Other / unknown",
        "Plastics and waste outside the recognised resin groups, or "
        "not yet identified.",
    ),
]


def seed_categories(apps, schema_editor):
    WasteCategory = apps.get_model("waste", "WasteCategory")
    for slug, name, description in CATEGORIES:
        WasteCategory.objects.get_or_create(
            slug=slug,
            defaults={"name": name, "description": description},
        )


def unseed_categories(apps, schema_editor):
    # Intentionally a no-op: rollback must not delete categories that
    # users or reports may depend on.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("waste", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_categories, unseed_categories),
    ]
