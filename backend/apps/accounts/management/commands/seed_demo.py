"""Seed an honest, clearly-labelled demo dataset for demos/training.

Creates real persisted records through the real model/service layer so
every screen, chart and ledger row in a demo is backed by actual
database state -- nothing is rendered from placeholders.

What it creates (idempotent -- safe to re-run):
    * demo users: admin / plant_manager / collector / citizen
      (password DEMO_PASSWORD, printed by the command, demo-only)
    * waste reports + one collection request (real model rows)
    * a plant with explicit material decisions + capacity snapshot
    * an approved credit rule + one rule-derived ledger posting
    * a baseline forecast over the REAL report series (honest
      baseline-naive-v1, never a fabricated ML number)
    * an approved carbon methodology (demo factor, clearly sourced as
      demo-only in factor_source)

What it deliberately does NOT create: classification results, model
predictions or fuel estimates -- those report their honest
not_trained/not_configured status until real models and labelled data
exist. No synthetic prediction is ever stored or displayed.

Usage:
    python manage.py seed_demo [--password ...] [--no-forecasts]
"""
from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.credits.models import EcoCreditRule
from apps.credits.services import approve_rule, post_transaction
from apps.plants.models import (
    CapacitySnapshot,
    Plant,
    PlantAcceptedMaterial,
)
from apps.predictions.models import CarbonMethodology
from apps.predictions.services import run_forecast

User = get_user_model()

DEMO_EMAILS = {
    "admin": "demo.admin@pyrox.example",
    "plant_manager": "demo.manager@pyrox.example",
    "collector": "demo.collector@pyrox.example",
    "citizen": "demo.citizen@pyrox.example",
}


class Command(BaseCommand):
    help = (
        "Seed an idempotent demo dataset (real rows only; no synthetic "
        "AI predictions -- model statuses stay honestly untrained)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default="DemoPass2026!",
            help="Password for all demo accounts (demo use only).",
        )
        parser.add_argument(
            "--no-forecasts",
            action="store_true",
            help="Skip creating the baseline forecast row.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        password = options["password"]
        created = {"users": 0, "reports": 0, "requests": 0, "plants": 0,
                   "rules": 0, "transactions": 0, "forecasts": 0,
                   "methodologies": 0}

        # --- users ---------------------------------------------------
        users = {}
        for role, email in DEMO_EMAILS.items():
            role_value = (
                User.Role.ADMINISTRATOR
                if role == "admin"
                else getattr(User.Role, role.upper(), User.Role.CITIZEN)
            )
            user, was_created = User.objects.get_or_create(
                email=email,
                defaults={
                    "password": password,
                    "first_name": "Demo",
                    "last_name": role.replace("_", " ").title(),
                    "role": role_value,
                    "privacy_consent": True,
                },
            )
            if was_created:
                user.set_password(password)
                user.save(update_fields=["password"])
                created["users"] += 1
            users[role] = user

        citizen = users["citizen"]

        # --- waste reports (real rows; no classification is faked) ---
        from apps.waste.models import WasteReport

        report_specs = [
            ("Two PET bottles by the gate", "pet"),
            ("Mixed HDPE containers", "hdpe"),
            ("Clean film offcuts", "ldpe"),
        ]
        for description, slug in report_specs:
            _, was_created = WasteReport.objects.get_or_create(
                owner=citizen,
                description=description,
                defaults={"status": "submitted"},
            )
            if was_created:
                created["reports"] += 1

        # --- one collection request ----------------------------------
        from apps.collection.models import CollectionRequest

        _, request_created = CollectionRequest.objects.get_or_create(
            requested_by=citizen,
            note="Demo pickup: bags by the gate",
            defaults={
                "priority": "high",
                "location_consent": False,
                "estimated_weight_kg": Decimal("12.50"),
            },
        )
        if request_created:
            created["requests"] += 1

        # --- plant with explicit material decisions -------------------
        plant, plant_created = Plant.objects.get_or_create(
            name="Demo Pyrolysis Plant",
            defaults={
                "latitude": Decimal("6.524400"),
                "longitude": Decimal("3.379200"),
                "address": "12 Demo Wharf Rd",
                "operating_status": "active",
                "daily_capacity_kg": Decimal("1500.00"),
            },
        )
        if plant_created:
            created["plants"] += 1
            from apps.waste.models import WasteCategory

            for slug, accepted in (("pet", True), ("hdpe", True),
                                   ("ldpe", False)):
                category = WasteCategory.objects.filter(slug=slug).first()
                if category is not None:
                    PlantAcceptedMaterial.objects.get_or_create(
                        plant=plant,
                        category=category,
                        defaults={"is_accepted": accepted},
                    )
            CapacitySnapshot.objects.get_or_create(
                plant=plant,
                snapshot_date=timezone.localdate(),
                defaults={
                    "available_kg": Decimal("500.00"),
                    "total_kg": Decimal("1000.00"),
                    "provenance": "measured",
                    "note": "Demo morning scale reading",
                    "recorded_by": users["plant_manager"],
                },
            )

        # --- approved credit rule + one rule-derived posting ----------
        rule, rule_created = EcoCreditRule.objects.get_or_create(
            name="Demo reported plastic credit",
            version=1,
            defaults={
                "formula_id": "factor_x_quantity_v1",
                "factor": Decimal("2.5000"),
                "quantity_unit": "kg",
                "description": "Demo factor: credits per kg reported.",
                "created_by": users["admin"],
            },
        )
        if rule_created:
            created["rules"] += 1
        if not rule.is_active:
            approve_rule(rule, approver=users["admin"])

        _, tx_created = post_transaction(
            user=citizen,
            amount=Decimal("12.5000"),  # 2.5 * 5 kg
            transaction_type="earn",
            idempotency_key="demo-seed-earn-1",
            provenance="rule_derived",
            rule=rule,
            reference="demo-seed",
            note="Demo posting (5 kg reported, rule-derived).",
            posted_by=users["admin"],
        )
        # idempotent: a re-run returns the original row (created=False)
        if tx_created:
            created["transactions"] += 1

        # --- baseline forecast over the REAL series -------------------
        if not options["no_forecasts"]:
            from apps.predictions.models import Forecast

            if Forecast.objects.filter(
                target="waste_reports_per_day"
            ).exists():
                self.stdout.write(
                    "Forecast already present; skipped (re-run safe)."
                )
            else:
                try:
                    run_forecast(
                        target="waste_reports_per_day",
                        days=30,
                        horizon_days=7,
                        user=users["plant_manager"],
                    )
                    created["forecasts"] += 1
                except Exception as exc:  # noqa: BLE001 - report, don't hide
                    self.stderr.write(
                        f"Forecast skipped "
                        f"({exc.__class__.__name__}: {exc})."
                    )

        # --- approved carbon methodology (demo-only factor) -----------
        methodology, meth_created = CarbonMethodology.objects.get_or_create(
            name="Demo landfill baseline",
            version="demo-v1",
            defaults={
                "baseline": (
                    "Open landfill disposal of the same material weight "
                    "(DEMO baseline -- replace with a reviewed source "
                    "before any real claim)."
                ),
                "boundaries": "Gate-to-gate; transport excluded.",
                "emission_factor_kg_co2e_per_kg": Decimal("1.200000"),
                "factor_source": (
                    "DEMO factor set (not for real-world claims) v1"
                ),
                "geography": "Demo region",
                "created_by": users["admin"],
            },
        )
        if meth_created:
            created["methodologies"] += 1
        if not methodology.is_active:
            # Invariant: exactly one active methodology (same rule the
            # approve endpoint enforces).
            CarbonMethodology.objects.filter(is_active=True).exclude(
                pk=methodology.pk
            ).update(is_active=False)
            methodology.is_active = True
            methodology.approved_by = users["admin"]
            methodology.approved_at = timezone.now()
            methodology.save()

        self.stdout.write(
            self.style.SUCCESS(
                "Demo seed complete: "
                + ", ".join(f"{k}={v}" for k, v in created.items())
                + " (0 = already present; re-run is safe)."
            )
        )
        self.stdout.write(
            "Demo logins (change the password outside demos): "
            + ", ".join(f"{r}={e}" for r, e in DEMO_EMAILS.items())
            + f" / password: {password}"
        )
        self.stdout.write(
            "Honest statuses preserved: no classification, fuel or "
            "ML forecast rows were fabricated."
        )
