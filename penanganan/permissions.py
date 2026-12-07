from rest_framework.permissions import SAFE_METHODS, BasePermission

from accounts.models import Profile


def _has_role(user, role):
    return user.is_authenticated and Profile.objects.filter(
        user=user,
        role=role,
    ).exists()


class IsManager(BasePermission):
    def has_permission(self, request, view):
        return _has_role(request.user, Profile.Role.MANAGER)


class CanSubmitDepositRequest(BasePermission):
    def has_permission(self, request, view):
        return (
            (request.method in SAFE_METHODS or request.method == "POST")
            and _has_role(request.user, Profile.Role.USER)
        )


class CanDeleteDepositRequest(BasePermission):
    def has_permission(self, request, view):
        return (
            (
                request.method in SAFE_METHODS
                or request.method in ("POST", "DELETE")
            )
            and (
                _has_role(request.user, Profile.Role.MANAGER)
                or _has_role(request.user, Profile.Role.USER)
            )
        )

    def has_object_permission(self, request, view, obj):
        if _has_role(request.user, Profile.Role.MANAGER):
            return True

        return (
            _has_role(request.user, Profile.Role.USER)
            and obj.pengguna_id == request.user.pk
            and obj.kategori_penanganan == "Menunggu"
        )


class CanManageSubmissionApi(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated:
            return False

        is_user = _has_role(user, Profile.Role.USER)
        is_manager = _has_role(user, Profile.Role.MANAGER)
        if request.method in SAFE_METHODS:
            return is_user or is_manager
        if request.method == "POST":
            return is_user
        return request.method in ("PUT", "PATCH", "DELETE") and (
            is_user or is_manager
        )

    def has_object_permission(self, request, view, obj):
        if _has_role(request.user, Profile.Role.MANAGER):
            return True

        if (
            not _has_role(request.user, Profile.Role.USER)
            or obj.pengguna_id != request.user.pk
        ):
            return False

        return (
            request.method in SAFE_METHODS
            or obj.kategori_penanganan == "Menunggu"
        )


class CanViewInspectionResults(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.method in SAFE_METHODS

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user.is_authenticated:
            return False
        if _has_role(user, Profile.Role.MANAGER):
            return True
        return (
            _has_role(user, Profile.Role.USER)
            and obj.pengguna_id == user.pk
        )
