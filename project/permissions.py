from rest_framework.permissions import BasePermission
from .models import User


class IsViewer(BasePermission):
    """Allow any authenticated user (viewer, analyst, admin)."""
    message = "Authentication required."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)


class IsAnalyst(BasePermission):
    """Allow analyst and admin only."""
    message = "Analyst or Admin role required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.has_min_role(User.Role.ANALYST)
        )


class IsAdmin(BasePermission):
    """Allow admin only."""
    message = "Admin role required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.has_min_role(User.Role.ADMIN)
        )


class IsAdminOrReadOnly(BasePermission):
    """
    Allow admins full access.
    Allow viewers/analysts read-only (GET, HEAD, OPTIONS).
    """
    message = "Admin role required to modify data."

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return True
        return request.user.has_min_role(User.Role.ADMIN)


class IsOwnerOrAdmin(BasePermission):
    """Object-level: owner of the transaction or admin can modify."""
    message = "You do not have permission to modify this record."

    def has_object_permission(self, request, view, obj):
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return True
        return obj.user == request.user or request.user.has_min_role(User.Role.ADMIN)