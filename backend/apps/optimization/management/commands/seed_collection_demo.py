"""Idempotent sample-data seeder for the optimization demonstration.

Creates exactly 20 FICTIONAL waste collection requests around
Kozhikode (codes S001-S020) from the spec table, each linked to a demo
``WasteSubmission`` carrying its composition and contamination, plus a
250 kg sample vehicle and an explicitly illustrative depot.

Honesty / safety rules:

* every record is flagged demo (``is_demo_request=True`` /
  ``is_demo=True``) and the coordinates are documented ILLUSTRATIVE
  sample points, not verified customer addresses;
* the seeder NEVER overwrites an existing row: requests are matched by
  ``code`` and submissions by ``code``; a re-run creates 0 rows;
* real (non-demo) user submissions are never touched;
* quantities are user-entered demo values, never measurements;
* codes are S001-S020 because W001-W007 are already used by the FAISS
  sample submissions -- the spec's W-ids are kept as the display label
  (``location_text``) so the table stays recognizable.

Run:  python manage.py seed_collection_demo
"""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import User
from apps.collection.models import (
    CollectionRequest,
    CollectionRequestStatus,
    Priority,
    Vehicle,
)
from apps.optimization.models import Depot
from apps.waste.models import WasteSubmission

D = Decimal

#: (code, spec_id, location, lat, lon, quantity_kg, composition, contamination_%, priority)
SAMPLE_LOCATIONS: list[tuple] = [
    ("S001", "W001", "Kozhikode Beach", "11.2588", "75.7804", 50,
     {"hdpe": 30, "pp": 20}, 3, "normal"),
    ("S002", "W002", "Mananchira", "11.2582", "75.7800", 35,
     {"pp": 20, "ldpe": 15}, 5, "normal"),
    ("S003", "W003", "Nadakkavu", "11.2740", "75.7800", 45,
     {"hdpe": 25, "pet": 20}, 4, "high"),
    ("S004", "W004", "West Hill", "11.2850", "75.7650", 60,
     {"hdpe": 35, "pp": 25}, 12, "normal"),
    ("S005", "W005", "Eranhipalam", "11.2750", "75.7900", 30,
     {"ldpe": 18, "pp": 12}, 6, "low"),
    ("S006", "W006", "Kallai", "11.2400", "75.7900", 40,
     {"hdpe": 20, "pp": 12, "pvc": 8}, 7, "normal"),
    ("S007", "W007", "Feroke", "11.1790", "75.8400", 70,
     {"hdpe": 40, "ldpe": 30}, 5, "high"),
    ("S008", "W008", "Ramanattukara", "11.1800", "75.8700", 55,
     {"pp": 30, "pet": 25}, 4, "normal"),
    ("S009", "W009", "Beypore", "11.1750", "75.8200", 45,
     {"hdpe": 25, "ldpe": 20}, 8, "normal"),
    ("S010", "W010", "Pantheerankavu", "11.2300", "75.8500", 35,
     {"pet": 20, "pp": 15}, 3, "low"),
    ("S011", "W011", "Mavoor", "11.2650", "75.9300", 80,
     {"hdpe": 45, "pp": 35}, 6, "high"),
    ("S012", "W012", "Kunnamangalam", "11.3050", "75.8800", 65,
     {"hdpe": 35, "ldpe": 30}, 5, "normal"),
    ("S013", "W013", "Medical College", "11.2850", "75.8500", 40,
     {"pp": 25, "pet": 15}, 9, "urgent"),
    ("S014", "W014", "Chevayur", "11.2700", "75.8200", 50,
     {"hdpe": 30, "pp": 20}, 4, "normal"),
    ("S015", "W015", "Thondayad", "11.2600", "75.8100", 30,
     {"ldpe": 18, "pet": 12}, 7, "low"),
    ("S016", "W016", "Vellimadukunnu", "11.3000", "75.8000", 55,
     {"hdpe": 30, "pp": 25}, 5, "normal"),
    ("S017", "W017", "Koduvally", "11.3350", "75.9000", 75,
     {"hdpe": 40, "ldpe": 35}, 6, "high"),
    ("S018", "W018", "Elathur", "11.3500", "75.7500", 40,
     {"pp": 25, "pet": 15}, 3, "normal"),
    ("S019", "W019", "Koyilandy", "11.4400", "75.7000", 90,
     {"hdpe": 50, "pp": 40}, 4, "high"),
    ("S020", "W020", "Balussery", "11.4450", "75.8350", 60,
     {"hdpe": 35, "ldpe": 25}, 8, "normal"),
]

DEMO_EMAIL = "demo.citizen@pyrox.example"

#: ILLUSTRATIVE depot coordinate (documented as such in the UI and in
#: the README) -- a central Kozhikode point for the academic demo only.
DEPOT = {
    "name": "Kozhikode demo depot",
    "latitude": "11.2588",
    "longitude": "75.7804",
    "note": (
        "ILLUSTRATIVE demonstration coordinate (Kozhikode Beach area) "
        "for the academic DBSCAN/GNN/DRL workflow. Not a verified "
        " depot facility."
    ),
}

VEHICLE = {
    "plate_number": "DEMO-KLK-250",
    "nickname": "Demo collection vehicle",
    "capacity_kg": "250",
}


class Command(BaseCommand):
    help = (
        "Idempotently seed 20 sample collection locations (S001-S020) "
        "around Kozhikode, a 250 kg sample vehicle and an illustrative "
        "depot for the optimization demonstration."
    )

    def handle(self, *args, **options):
        created = {"requests": 0, "submissions": 0, "vehicles": 0, "depots": 0}
        with transaction.atomic():
            citizen = self._demo_citizen()
            for row in SAMPLE_LOCATIONS:
                self._seed_location(row, citizen, created)
            self._seed_vehicle(created)
            self._seed_depot(created)
        self.stdout.write(
            self.style.SUCCESS(
                "seed_collection_demo: "
                f"{created['requests']} requests, "
                f"{created['submissions']} submissions, "
                f"{created['vehicles']} vehicle, "
                f"{created['depots']} depot created "
                "(existing rows untouched)."
            )
        )

    def _demo_citizen(self) -> User:
        user, _ = User.objects.get_or_create(
            email=DEMO_EMAIL,
            defaults={
                "first_name": "Demo",
                "last_name": "Citizen",
                "role": User.Role.CITIZEN,
            },
        )
        return user

    def _seed_location(self, row, citizen, created) -> None:
        code, spec_id, location, lat, lon, qty, composition, \
            contamination, priority = row

        defaults = {
            "created_by": citizen,
            "location_text": f"{location} ({spec_id})",
            "latitude": D(lat),
            "longitude": D(lon),
            "contamination_percent": D(contamination),
            "collection_required": True,
            "description": (
                f"Sample location {spec_id} at {location} -- "
                "illustrative coordinates for academic "
                "demonstration only."
            ),
            "prefill_source": "manual",
            "is_demo": True,
        }
        # Composition must be present at creation: WasteSubmission.save()
        # runs full_clean(), which rejects an all-zero composition.
        for slug, value in composition.items():
            defaults[f"{slug}_kg"] = D(value)
        submission, was_created = WasteSubmission.objects.get_or_create(
            code=code,
            defaults=defaults,
        )
        if was_created:
            created["submissions"] += 1

        if CollectionRequest.objects.filter(code=code).exists():
            return  # never overwrite an existing (possibly real) request

        request = CollectionRequest.objects.create(
            requested_by=citizen,
            submission=submission,
            is_demo_request=True,
            code=code,
            note=(
                f"Sample location {spec_id} -- {location}. Illustrative "
                "coordinates (academic demonstration, not a verified "
                "customer address)."
            ),
            priority=priority,
            status=CollectionRequestStatus.SCHEDULED,
            location_consent=True,
            latitude=D(lat),
            longitude=D(lon),
            estimated_weight_kg=D(qty),
        )
        created["requests"] += 1
        # Audit the seeded status without faking a human transition:
        from apps.collection.models import StatusEvent

        StatusEvent.objects.create(
            request=request,
            from_status=None,
            to_status=request.status,
            actor=citizen,
            note="seeded sample request (demo data)",
        )

    def _seed_vehicle(self, created) -> None:
        _, was_created = Vehicle.objects.get_or_create(
            plate_number=VEHICLE["plate_number"],
            defaults={
                "nickname": VEHICLE["nickname"],
                "capacity_kg": D(VEHICLE["capacity_kg"]),
                "active": True,
            },
        )
        if was_created:
            created["vehicles"] += 1

    def _seed_depot(self, created) -> None:
        _, was_created = Depot.objects.get_or_create(
            name=DEPOT["name"],
            defaults={
                "latitude": D(DEPOT["latitude"]),
                "longitude": D(DEPOT["longitude"]),
                "is_illustrative": True,
                "note": DEPOT["note"],
                "active": True,
            },
        )
        if was_created:
            created["depots"] += 1
