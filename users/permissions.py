from rest_framework.permissions import BasePermission

from users.models import User


class IsWalletUser(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.Role.USER
