"""Idempotent FAISS demo data seeder (spec sections 4 and 10).

Creates at least 30 FICTIONAL demo pyrolysis plants across Kerala and
nearby South Indian locations plus the seven sample waste submissions
W001-W007 used to demonstrate the FAISS recommendation pipeline.

Honesty rules honoured here:

* every plant is flagged ``is_demo=True`` with a fictional name and
  fictional contact details -- no real company identities, phone
  numbers or business claims are invented as real;
* the seeder is idempotent: plants are matched by name and NEVER
  overwritten or deleted on re-run, so manually registered plants are
  untouched;
* quantities, capacities and contamination limits are internally
  consistent (available <= batch <= daily where stated);
* sample waste quantities are ``user_entered`` demo values -- nothing
  here is model output.

Run:  python manage.py seed_faiss_demo
"""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import User
from apps.plants.models import (
    CapacityProvenance,
    CapacitySnapshot,
    Plant,
    PlantAcceptedMaterial,
    PlantApprovalStatus,
    PlantOperatingStatus,
)
from apps.waste.models import PLASTIC_SLUGS, WasteCategory, WasteSubmission

D = Decimal

#: (name, city, district, lat, lon, materials, min_kg, daily_kg,
#:  batch_kg, available_kg, contamination_% , radius_km, extras)
#: extras keys: mixed, service, vehicle, pickup, status, accepting,
#: approval.
PLANTS: list[tuple] = [
    # --- the ten table records from the spec (P001-P010) -------------
    ("Green Energy Plant", "Kozhikode", "Kozhikode", "11.2588", "75.7804",
     ["hdpe", "pp"], 50, 1000, 1000, 500, 5, 30, {}),
    ("Eco Pyrolysis Plant", "Malappuram", "Malappuram", "11.0510", "76.0710",
     ["hdpe", "pp", "ldpe"], 100, 800, 800, 400, 10, 50, {}),
    ("Plastic Recovery Plant", "Kannur", "Kannur", "11.8745", "75.3704",
     ["pp", "ldpe"], 50, 600, 600, 300, 5, 25, {}),
    ("Future Fuel Plant", "Thrissur", "Thrissur", "10.5276", "76.2144",
     ["hdpe", "pet"], 100, 1200, 1200, 700, 3, 40, {}),
    ("Clean Energy Plant", "Ernakulam", "Ernakulam", "9.9816", "76.2999",
     ["hdpe", "pp", "ps"], 200, 2000, 2000, 1000, 8, 60, {}),
    ("Recycle Tech Plant", "Kalpetta", "Wayanad", "11.6854", "76.1320",
     ["hdpe"], 50, 500, 500, 200, 5, 20, {}),
    ("Sustainable Fuel Plant", "Palakkad", "Palakkad", "10.7867", "76.6548",
     ["pp", "ldpe"], 100, 1000, 1000, 600, 10, 35, {}),
    ("Green Process Plant", "Kottayam", "Kottayam", "9.5916", "76.5222",
     ["hdpe", "pp", "ldpe", "ps"], 50, 1500, 1500, 800, 5, 45, {}),
    ("Eco Waste Plant", "Thiruvananthapuram", "Thiruvananthapuram",
     "8.5241", "76.9366", ["pet", "pp"], 100, 900, 900, 450, 5, 30, {}),
    ("Modern Pyrolysis Plant", "Alappuzha", "Alappuzha", "9.4981", "76.3388",
     ["hdpe", "pp"], 100, 700, 700, 250, 3, 25, {}),
    # --- twenty-six more diverse records (P011-P036) -----------------
    ("Backwaters Fuel Plant", "Alappuzha", "Alappuzha", "9.5000", "76.3200",
     ["pet", "pp", "ps"], 25, 650, 650, 320, 8, 28,
     {"service": True, "pickup": 50}),
    ("Malabar Recovery Plant", "Kozhikode", "Kozhikode", "11.3200",
     "75.7900", ["ldpe", "lldpe", "pp"], 50, 900, 900, 420, 7, 32, {}),
    ("Palakkad PVC Specialists", "Palakkad", "Palakkad", "10.7700",
     "76.6300", ["pvc", "hdpe", "pp"], 100, 750, 750, 350, 4, 40,
     {"service": True, "pickup": 80}),
    ("Idukki Green Fuel", "Idukki", "Idukki", "9.8471", "76.9715",
     ["hdpe", "pp"], 50, 450, 450, 180, 5, 55, {"service": False}),
    ("Kollam Energy Plant", "Kollam", "Kollam", "8.8932", "76.6141",
     ["hdpe", "pp", "pet"], 75, 850, 850, 400, 6, 30, {}),
    ("Kasaragod Eco Plant", "Kasaragod", "Kasaragod", "12.4996", "74.9869",
     ["pp", "ldpe"], 50, 550, 550, 260, 9, 35, {}),
    ("Thrissur Mixed Plastic Works", "Thrissur", "Thrissur", "10.5600",
     "76.2100", ["hdpe", "pp", "ldpe", "pet", "ps", "lldpe", "other"],
     25, 1800, 1800, 900, 10, 45, {"mixed": True}),
    ("Ernakulam PVC Recovery", "Ernakulam", "Ernakulam", "9.9900", "76.3000",
     ["pvc", "other", "hdpe"], 50, 600, 600, 300, 3, 35,
     {"service": True, "pickup": 60}),
    ("Wayanad Forest Fuel", "Kalpetta", "Wayanad", "11.7000", "76.1000",
     ["hdpe", "ldpe"], 40, 400, 400, 150, 6, 48,
     {"service": True, "pickup": 120}),
    ("Kottayam Film Recycling", "Kottayam", "Kottayam", "9.5500", "76.5100",
     ["ldpe", "lldpe"], 30, 700, 700, 330, 8, 26, {}),
    ("TVM Polymer Pyrolysis", "Thiruvananthapuram", "Thiruvananthapuram",
     "8.5000", "76.9500", ["hdpe", "pp", "ps"], 100, 1400, 1400, 650, 5,
     40, {}),
    ("Kannur Coastal Energy", "Kannur", "Kannur", "11.9000", "75.4000",
     ["hdpe", "pp"], 60, 780, 780, 360, 7, 33, {}),
    ("Malappuram Recovery Works", "Malappuram", "Malappuram", "11.0200",
     "76.0900", ["pet", "pp", "other"], 50, 950, 950, 470, 9, 38,
     {"mixed": True}),
    ("Coimbatore South Indian Fuels", "Coimbatore", "Coimbatore", "11.0168",
     "76.9558", ["hdpe", "pp", "ldpe"], 100, 1600, 1600, 750, 6, 50,
     {"service": True, "pickup": 150}),
    ("Mangaluru Coastal Pyrolysis", "Mangaluru", "Dakshina Kannada",
     "12.9141", "74.8560", ["hdpe", "pet", "ps"], 80, 1100, 1100, 520, 5,
     45, {}),
    ("Madurai Southern Fuel", "Madurai", "Madurai", "9.9252", "78.1198",
     ["pp", "ldpe", "lldpe"], 50, 820, 820, 390, 8, 42, {}),
    ("Bengaluru Metro Recycling", "Bengaluru", "Bengaluru Urban",
     "12.9716", "77.5946", ["hdpe", "pp", "pet", "ps"], 25, 2500, 2500,
     1200, 4, 30, {"service": True, "pickup": 200}),
    ("Hyderabad Deccan Pyrolysis", "Hyderabad", "Hyderabad", "17.3850",
     "78.4867", ["hdpe", "pp"], 150, 2200, 2200, 950, 7, 60, {}),
    ("Nilgiris Mountain Fuel", "Ooty", "Nilgiris", "11.4102", "76.6950",
     ["hdpe"], 40, 350, 350, 120, 5, 36,
     {"service": False, "status": "maintenance"}),
    ("Pondicherry Shore Energy", "Puducherry", "Puducherry", "11.9416",
     "79.8300", ["pet", "ldpe"], 50, 680, 680, 300, 6, 30, {}),
    ("Kozhikode PVC Recycling Plant", "Kozhikode", "Kozhikode", "11.2700",
     "75.7600", ["pvc", "hdpe", "pp", "other"], 50, 700, 700, 350, 4, 30,
     {"service": True, "pickup": 70}),
    # Plants that demonstrate the pre-FAISS filters --------------------
    ("Pending Eco Plant", "Kozhikode", "Kozhikode", "11.2400", "75.7700",
     ["hdpe", "pp"], 50, 900, 900, 450, 5, 30, {"approval": "pending"}),
    ("Rejected Fuel Plant", "Thrissur", "Thrissur", "10.5400", "76.2300",
     ["hdpe"], 50, 600, 600, 300, 5, 30, {"approval": "rejected"}),
    ("Silent River Plant", "Ernakulam", "Ernakulam", "9.9700", "76.2800",
     ["hdpe", "pp"], 50, 800, 800, 400, 5, 35, {"accepting": False}),
    ("Paused Garden Plant", "Kottayam", "Kottayam", "9.5800", "76.5300",
     ["pp"], 50, 500, 500, 250, 5, 30, {"status": "paused"}),
    ("Harbour Full Plant", "Ernakulam", "Ernakulam", "9.9600", "76.3100",
     ["hdpe", "pp"], 50, 700, 700, 0, 5, 30, {}),
]

#: Sample waste submissions W001-W007 (spec section 10). Quantities are
#: user-entered demo values; expected plant sets are NEVER hardcoded --
#: the recommendation is evaluated dynamically against the DB.
SAMPLE_WASTES: list[tuple] = [
    ("W001", "Kozhikode", "11.2588", "75.7804",
     {"hdpe": 100, "pp": 50}, 3, True,
     "Mixed HDPE and PP from a neighbourhood drive."),
    ("W002", "Kannur", "11.8745", "75.3704",
     {"hdpe": 200}, 4, True, "HDPE-only rigids from a market."),
    ("W003", "Malappuram", "11.0510", "76.0710",
     {"pp": 100, "ldpe": 100}, 5, True, "PP and LDPE film mix."),
    ("W004", "Thrissur", "10.5276", "76.2144",
     {"hdpe": 100, "pp": 100}, 12, True,
     "Heavily contaminated mixed rigid batch."),
    ("W005", "Ernakulam", "9.9816", "76.2999",
     {"hdpe": 400, "pp": 300}, 2, True, "Large clean HDPE/PP batch."),
    ("W006", "Kozhikode", "11.2588", "75.7804",
     {"hdpe": 100, "pp": 50, "pvc": 20}, 2, True,
     "Mixed batch containing PVC."),
    ("W007", "Kozhikode", "11.2588", "75.7804",
     {"pvc": 200}, 2, True, "PVC-only batch."),
]

DEMO_CITIZEN_EMAIL = "demo.citizen@pyrox.example"


class Command(BaseCommand):
    help = (
        "Idempotently seed 30+ fictional demo plants and the sample "
        "waste submissions W001-W007 for the FAISS demonstration."
    )

    def handle(self, *args, **options):
        created = {"plants": 0, "materials": 0, "snapshots": 0,
                   "submissions": 0}
        categories = {c.slug: c for c in WasteCategory.objects.all()}
        missing = [s for s in PLASTIC_SLUGS if s not in categories]
        if missing:
            self.stderr.write(
                f"Missing waste categories: {', '.join(missing)} "
                "(run migrations first)."
            )
            return

        with transaction.atomic():
            for row in PLANTS:
                self._seed_plant(row, categories, created)
            citizen = self._demo_citizen()
            for row in SAMPLE_WASTES:
                self._seed_submission(row, citizen, created)

        self.stdout.write(
            self.style.SUCCESS(
                "seed_faiss_demo: "
                f"{created['plants']} plants created, "
                f"{created['materials']} material rows, "
                f"{created['snapshots']} capacity snapshots, "
                f"{created['submissions']} sample submissions "
                "(existing rows untouched)."
            )
        )

    # ------------------------------------------------------------------
    def _seed_plant(self, row, categories, created) -> None:
        (name, city, district, lat, lon, materials, min_kg, daily, batch,
         available, contamination, radius, extras) = row
        defaults = {
            "latitude": D(lat),
            "longitude": D(lon),
            "address": f"{city}, {extras.get('state', 'Kerala')}",
            "state": extras.get("state", "Kerala"),
            "district": district,
            "city": city,
            # Fictional demo contact -- never a real person/business.
            "contact_person": "Demo Plant Coordinator",
            "contact_email": "demo-plant@pyrox.example",
            "contact_phone": "+00-000-0000",
            "operating_status": extras.get(
                "status", PlantOperatingStatus.ACTIVE
            ),
            "daily_capacity_kg": D(daily),
            "batch_capacity_kg": D(batch),
            "min_waste_kg": D(min_kg),
            "max_contamination_percent": D(contamination),
            "collection_radius_km": D(radius),
            "accepts_mixed_plastic": bool(extras.get("mixed", False)),
            "provides_collection_service": bool(extras.get("service", False)),
            "vehicle_capacity_kg": (
                D(extras["vehicle"]) if extras.get("vehicle") else None
            ),
            "pickup_charge": (
                D(extras["pickup"]) if extras.get("pickup") else D("0")
            ),
            "approval_status": extras.get(
                "approval", PlantApprovalStatus.APPROVED
            ),
            "accepting_requests": bool(extras.get("accepting", True)),
            "is_demo": True,
            "receiving_constraints": (
                "Fictional demo plant for academic demonstration."
            ),
        }
        plant, was_created = Plant.objects.get_or_create(
            name=name, defaults=defaults
        )
        if was_created:
            created["plants"] += 1
        elif not plant.is_demo:
            # Never modify a manually registered plant.
            return

        for slug in materials:
            _, mat_created = PlantAcceptedMaterial.objects.get_or_create(
                plant=plant,
                category=categories[slug],
                defaults={"is_accepted": True},
            )
            if mat_created:
                created["materials"] += 1

        if not plant.capacity_snapshots.exists():
            CapacitySnapshot.objects.create(
                plant=plant,
                available_kg=D(available),
                total_kg=D(daily),
                provenance=CapacityProvenance.USER_ENTERED,
                note="Initial demo availability (seeded).",
            )
            created["snapshots"] += 1

    def _demo_citizen(self) -> User:
        user, _ = User.objects.get_or_create(
            email=DEMO_CITIZEN_EMAIL,
            defaults={
                "first_name": "Demo",
                "last_name": "Citizen",
                "role": User.Role.CITIZEN,
            },
        )
        return user

    def _seed_submission(self, row, citizen, created) -> None:
        code, location, lat, lon, composition, contamination, \
            collection_required, description = row
        defaults = {
            "created_by": citizen,
            "location_text": location,
            "latitude": D(lat),
            "longitude": D(lon),
            "contamination_percent": D(contamination),
            "collection_required": collection_required,
            "description": description,
            "prefill_source": "manual",
            "is_demo": True,
        }
        for slug in PLASTIC_SLUGS:
            defaults[f"{slug}_kg"] = D(composition.get(slug, 0))
        _, was_created = WasteSubmission.objects.get_or_create(
            code=code, defaults=defaults
        )
        if was_created:
            created["submissions"] += 1
