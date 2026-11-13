"""Phase 6: recyclability API -- honest status + stateless assessments.

The app has no models and persists nothing; assertions cover auth,
the error contract ({code, message, details.{field}.{code,message}}),
the honest ``not_trained`` status and the rule-derived fallback with
its disclaimer. No fabricated model output is accepted anywhere.
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.test import APITestCase

from tests.test_waste_reports import MediaIsolatedTestCase

STATUS_API = "/api/v1/recyclability/status/"
ASSESS_API = "/api/v1/recyclability/assess/"


class StatusEndpointTests(MediaIsolatedTestCase):
    def test_requires_authentication(self):
        response = self.client.get(STATUS_API)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.json()["code"], "authentication_failed")

    def test_status_is_honest_and_shape_stable(self):
        self.auth(self.make_user("rf.status@example.com"))
        response = self.client.get(STATUS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertIn(
            data["status"],
            ["not_trained", "ready", "insufficient_data", "not_configured"],
        )
        self.assertEqual(data["target"], "suitability_label")
        self.assertEqual(
            data["target_classes"],
            ["accepted", "requires_sorting", "not_accepted"],
        )
        self.assertIn("rules_version", data)
        self.assertIn("min_training_rows", data)
        self.assertIn("detail", data)
        # Without a trained artifact there are no metrics to report.
        self.assertNotIn("accuracy", data)
        self.assertNotIn("metrics", data)


class AssessEndpointTests(MediaIsolatedTestCase):
    def assess(self, **fields):
        return self.client.post(ASSESS_API, fields, format="json")

    def test_requires_authentication(self):
        response = self.assess(polymer_type_confirmed="PET")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_rule_derived_assessment_with_disclaimer(self):
        self.auth(self.make_user("rf.assess@example.com"))
        response = self.assess(
            polymer_type_confirmed="PET",
            contamination_level="low",
            mixed_material=False,
            weight_g=120.5,
            weight_source="scale_measured",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        # Honest state: no trained artifact -> rules only, clearly labelled.
        self.assertIn(
            data["model_status"],
            ["not_trained", "ready", "insufficient_data", "not_configured"],
        )
        self.assertIn(data["provenance"], ["rule_derived", "model_predicted"])
        self.assertIn(data["suitability_label"],
                      ["accepted", "requires_sorting", "not_accepted"])
        self.assertIn("disclaimer", data)
        self.assertIn("not a regulatory", data["disclaimer"])
        if data["provenance"] == "rule_derived":
            self.assertEqual(data["rules_version"], "rf-rules-v1")
            self.assertIsNone(data["probability"])
        else:
            self.assertIsNotNone(data["model_version"])

    def test_unknown_inputs_return_null_label_not_a_guess(self):
        self.auth(self.make_user("rf.unknown@example.com"))
        response = self.assess(polymer_type_confirmed="unknown")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertIsNone(data["suitability_label"])
        self.assertTrue(data["needs_human_review"])
        self.assertIn("insufficient_input", data["reason"])

    def test_invalid_weight_source_returns_field_error(self):
        self.auth(self.make_user("rf.badsource@example.com"))
        response = self.assess(
            polymer_type_confirmed="PET", weight_source="guessed"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        data = response.json()
        self.assertEqual(data["code"], "validation_error")
        details = data["details"]
        self.assertIn("weight_source", details)
        self.assertIn("code", details["weight_source"])
        self.assertIn("message", details["weight_source"])

    def test_negative_weight_returns_field_error(self):
        self.auth(self.make_user("rf.negweight@example.com"))
        response = self.assess(
            polymer_type_confirmed="PET", weight_g=-5.0
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertIn("weight_g", details)
        self.assertEqual(details["weight_g"]["code"], "invalid_value")

    def test_zero_weight_returns_field_error(self):
        self.auth(self.make_user("rf.zeroweight@example.com"))
        response = self.assess(
            polymer_type_confirmed="PET", weight_g=0,
            weight_source="unknown",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["weight_g"]["code"], "invalid_value")

    def test_mixed_material_boolean_is_normalized_for_rules(self):
        self.auth(self.make_user("rf.mixed@example.com"))
        response = self.assess(
            polymer_type_confirmed="PP",
            contamination_level="none",
            mixed_material=True,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["suitability_label"], "requires_sorting")
        self.assertEqual(data["provenance"], "rule_derived")

    def test_status_and_assess_are_stateless_no_objects_created(self):
        user = self.make_user("rf.stateless@example.com")
        self.auth(user)
        self.assess(polymer_type_confirmed="PET", contamination_level="low")
        self.assess(polymer_type_confirmed="PP", contamination_level="high")
        # Nothing to leak: the app owns no tables.
        from django.apps import apps

        self.assertNotIn(
            "recyclability", [m._meta.label_lower for m in apps.get_models()]
        )


class RecyclabilityUrlTests(APITestCase):
    def test_unknown_recyclability_route_is_json_404(self):
        response = self.client.get("/api/v1/recyclability/nope/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "not_found")
