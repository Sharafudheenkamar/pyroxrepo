"""Authentication and profile endpoints."""
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from apps.accounts.models import User
from apps.accounts.serializers import (
    ChangePasswordSerializer,
    LogoutSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    PyroXTokenObtainPairSerializer,
    RegisterSerializer,
    UserSerializer,
)


def _revoke_all_refresh_tokens(user: User) -> int:
    """Blacklist every outstanding refresh token for `user`.

    Used by password change/reset: changing the credential must end
    every existing session, not just the caller's. Returns the number
    of tokens newly blacklisted.
    """
    count = 0
    for outstanding in OutstandingToken.objects.filter(user=user):
        try:
            RefreshToken(outstanding.token).blacklist()
            count += 1
        except TokenError:
            # Already blacklisted/expired -- nothing to do.
            pass
    return count


class RegisterView(generics.CreateAPIView):
    """
    POST /api/v1/auth/register/ -- create a citizen account.

    Role is forced to `citizen` in the serializer; client-supplied
    role values are ignored (mass-assignment protection).
    """

    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = "anon"
    print("RegisterView initialized with throttle_scope:", throttle_scope)

class LoginView(TokenObtainPairView):
    """POST /api/v1/auth/login/ -- returns access/refresh + role."""

    serializer_class = PyroXTokenObtainPairSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = "anon"


class LogoutView(APIView):
    """
    POST /api/v1/auth/logout/ -- revoke a refresh token.

    Accepts {"refresh": "..."} and blacklists it so it can no longer
    be used to obtain new access tokens.
    """

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = LogoutSerializer

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            token.blacklist()
        except TokenError:
            # Already invalid/expired: logout is idempotent.
            pass
        return Response(
            {"code": "ok", "message": "Signed out."}, status=status.HTTP_200_OK
        )


class MeView(generics.RetrieveUpdateAPIView):
    """GET/PATCH /api/v1/me/ -- current user's own profile only."""

    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self) -> User:
        # Always the requesting user: no IDOR surface by construction.
        return self.request.user


class ChangePasswordView(APIView):
    """POST /api/v1/auth/change-password/ -- rotate the caller's password.

    Verifies `current_password`, runs Django's validator chain on
    `new_password`, then blacklists EVERY outstanding refresh token so
    every existing session (including this one) is revoked. The app
    signs the user out after a successful change.
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        _revoke_all_refresh_tokens(user)
        return Response(
            {
                "code": "ok",
                "message": "Password changed. Every session was signed out.",
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetRequestView(APIView):
    """POST /api/v1/auth/password-reset/ -- step 1: request a reset link.

    Always answers with the same generic 200 whether or not the
    address exists (no account enumeration). Throttled per scope. The
    emailed link opens the dashboard's reset page (real email delivery
    needs SMTP -- console backend in dev, see EMAIL_* settings).
    """

    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        user = User.objects.filter(email__iexact=email).first()
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = request.build_absolute_uri(
                f"/dashboard/password-reset/confirm/{uid}/{token}/"
            )
            send_mail(
                subject="PyroX password reset",
                message=(
                    "Someone asked to reset the password for this PyroX "
                    "account. If it was you, open this link to choose a "
                    f"new one:\n\n{reset_url}\n\nIf it was not you, ignore "
                    "this message -- the password stays unchanged."
                ),
                from_email=None,  # uses DEFAULT_FROM_EMAIL
                recipient_list=[user.email],
                fail_silently=False,
            )
        # Generic answer: never reveal whether the address exists.
        return Response(
            {
                "code": "ok",
                "message": "If that address has an account, a reset "
                "link has been sent.",
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    """POST /api/v1/auth/password-reset/confirm/ -- step 2: set a new password.

    `uid` + `token` come from the emailed link (Django's
    `default_token_generator`: single-use, expires with
    `PASSWORD_RESET_TIMEOUT`). On success every refresh token for the
    account is blacklisted, so no old session survives the reset.
    """

    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user_pk = urlsafe_base64_decode(
                serializer.validated_data["uid"]
            ).decode()
            user = User.objects.get(pk=user_pk)
        except (ValueError, TypeError, UnicodeDecodeError, User.DoesNotExist):
            return Response(
                {
                    "code": "validation_error",
                    "message": "This reset link is not valid.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not default_token_generator.check_token(
            user, serializer.validated_data["token"]
        ):
            return Response(
                {
                    "code": "validation_error",
                    "message": "This reset link has expired or was already "
                    "used. Request a new one.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        _revoke_all_refresh_tokens(user)
        return Response(
            {
                "code": "ok",
                "message": "Password reset. Every session was signed out.",
            },
            status=status.HTTP_200_OK,
        )
