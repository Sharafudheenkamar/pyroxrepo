"""Role-based permission helpers. The backend is the security boundary."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.accounts.models import User


class IsAdministrator(BasePermission):
    message = "Administrator role required."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_administrator)


class IsCollector(BasePermission):
    message = "Collector role required."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_collector)


class IsPlantManager(BasePermission):
    message = "Plant manager role required."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_plant_manager)


class IsAdministratorOrReadOnly(BasePermission):
    """Any authenticated user may read; only administrators may write."""

    message = "Administrator role required for this operation."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return user.is_administrator


def role_or_403(user: User, *roles: str) -> bool:
    """Ownership/assignment guard helper for detail views (IDOR defence)."""
    return bool(user and user.is_authenticated and user.role in roles)
