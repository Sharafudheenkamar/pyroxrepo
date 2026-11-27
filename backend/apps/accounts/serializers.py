"""Account serializers: registration, profile, JWT payloads."""
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.accounts.models import User


class RegisterSerializer(serializers.ModelSerializer):
    """Self-registration. Role is always `citizen` -- never client-set."""

    password = serializers.CharField(
        write_only=True, required=True, validators=[validate_password]
    )

    class Meta:
        model = User
        fields = ["id", "email", "password", "first_name", "last_name", "role"]
        read_only_fields = ["id", "role"]

    def create(self, validated_data: dict) -> User:
        validated_data["role"] = User.Role.CITIZEN
        return User.objects.create_user(**validated_data)


class UserSerializer(serializers.ModelSerializer):
    """
    Profile read/update. `role` is read-only: changing roles is an
    administrator-only workflow (not implemented via mass assignment).
    """

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "phone",
            "privacy_consent",
            "privacy_consent_at",
            "date_joined",
        ]
        read_only_fields = ["id", "email", "role", "date_joined", "privacy_consent_at"]

    def update(self, instance: User, validated_data: dict) -> User:
        consent = validated_data.get("privacy_consent")
        if consent is True and not instance.privacy_consent:
            validated_data["privacy_consent_at"] = timezone.now()
        elif consent is False:
            validated_data["privacy_consent_at"] = None
        return super().update(instance, validated_data)


class PyroXTokenObtainPairSerializer(TokenObtainPairSerializer):
    """JWT login that also returns role + name for role-aware navigation."""

    @classmethod
    def get_token(cls, user: User):
        token = super().get_token(user)
        token["role"] = user.role
        token["email"] = user.email
        token["first_name"] = user.first_name
        return token

    def validate(self, attrs: dict) -> dict:
        # Login emails are matched case-insensitively: mobile keyboards
        # frequently auto-capitalize the first letter, which used to
        # fail with a generic 401. Resolve the stored address first so
        # the exact USERNAME_FIELD lookup inside authenticate() still
        # succeeds; unknown addresses are passed through unchanged and
        # fail exactly as before.
        email = str(attrs.get(self.username_field, "")).strip()
        if email:
            stored = (
                User.objects.filter(email__iexact=email)
                .values_list("email", flat=True)
                .first()
            )
            if stored:
                attrs[self.username_field] = stored
        data = super().validate(attrs)
        data["role"] = self.user.role
        data["first_name"] = self.user.first_name
        return data


class LogoutSerializer(serializers.Serializer):
    """Blacklists the supplied refresh token (revocation on logout)."""

    refresh = serializers.CharField(required=True)

    def validate(self, attrs: dict) -> dict:
        # Handled in the view with TokenError handling; this just
        # enforces presence/type.
        if not attrs.get("refresh"):
            raise serializers.ValidationError({"refresh": "This field is required."})
        return attrs


class ChangePasswordSerializer(serializers.Serializer):
    """Authenticated password rotation (Phase C).

    `current_password` is verified against the stored hash before any
    change; `new_password` runs Django's full validator chain.
    """

    current_password = serializers.CharField(required=True, write_only=True)
    new_password = serializers.CharField(
        required=True, write_only=True, validators=[validate_password]
    )

    def validate_current_password(self, value: str) -> str:
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value


class PasswordResetRequestSerializer(serializers.Serializer):
    """Step 1: ask for a reset link.

    The view always answers with the same generic message whether or
    not the address exists (no account enumeration); this serializer
    only validates shape.
    """

    email = serializers.EmailField(required=True)


class PasswordResetConfirmSerializer(serializers.Serializer):
    """Step 2: consume the emailed token and set a new password."""

    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(
        required=True, write_only=True, validators=[validate_password]
    )
