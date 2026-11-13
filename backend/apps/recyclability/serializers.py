"""Input validation for the stateless assessment endpoint."""
from rest_framework import serializers

from ai.tabular_schema import WEIGHT_SOURCES


class RecyclabilityAssessSerializer(serializers.Serializer):
    """Feature payload mirroring the ground-truth CSV feature columns.

    Free-text fields stay free text (the CSV schema is deliberately
    vocabulary-light); only fields with a documented closed vocabulary
    are choices. Nothing here is a prediction -- inputs only.
    """

    polymer_type_confirmed = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=100
    )
    weight_g = serializers.FloatField(required=False, allow_null=True)
    weight_source = serializers.ChoiceField(
        choices=WEIGHT_SOURCES, required=False, default="unknown"
    )
    colour = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=100
    )
    contamination_level = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=100
    )
    condition = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=100
    )
    resin_code = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=50
    )
    resin_code_evidence = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=100
    )
    mixed_material = serializers.BooleanField(
        required=False, allow_null=True
    )
    local_collection_acceptance = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=100
    )
    plant_id = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=100
    )

    def validate_weight_g(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError(
                {"code": "invalid_value",
                 "message": "weight_g must be a positive number; use "
                 "weight_source=unknown with an empty weight instead."}
            )
        return value

    def to_feature_dict(self) -> dict:
        """Normalize to the tabular feature keys used by the adapter."""
        data = self.validated_data
        features = {
            key: data.get(key)
            for key in (
                "polymer_type_confirmed",
                "weight_g",
                "weight_source",
                "colour",
                "contamination_level",
                "condition",
                "resin_code",
                "resin_code_evidence",
                "local_collection_acceptance",
                "plant_id",
            )
        }
        mixed = data.get("mixed_material")
        features["mixed_material"] = (
            None if mixed is None else ("yes" if mixed else "no")
        )
        weight = features.get("weight_g")
        features["weight_g"] = "" if weight is None else str(weight)
        return features
