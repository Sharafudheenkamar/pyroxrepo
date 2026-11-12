"""Authentication and profile endpoints."""
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.accounts.models import User
from apps.accounts.serializers import (
    LogoutSerializer,
    PyroXTokenObtainPairSerializer,
    RegisterSerializer,
    UserSerializer,
)


class RegisterView(generics.CreateAPIView):
    """
    POST /api/v1/auth/register/ -- create a citizen account.

    Role is forced to `citizen` in the serializer; client-supplied
    role values are ignored (mass-assignment protection).
    """

    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = "anon"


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
