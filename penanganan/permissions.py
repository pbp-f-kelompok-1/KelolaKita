from rest_framework.permissions import SAFE_METHODS, BasePermission

from accounts.models import Profile


def user_has_role(user, *roles):
    return (
        user is not None
        and user.is_authenticated
        and bool(roles)
        and Profile.objects.filter(
            user=user,
            role__in=roles,
        ).exists()
    )


class CanAccessSubmissionApi(BasePermission):
    read_roles = (
        Profile.Role.USER,
        Profile.Role.MANAGER,
        Profile.Role.PARTNER,
    )
    write_roles = (
        Profile.Role.USER,
        Profile.Role.MANAGER,
    )
    write_methods = ("POST", "PUT", "PATCH", "DELETE")
    object_write_methods = ("PUT", "PATCH", "DELETE")

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return user_has_role(request.user, *self.read_roles)
        if request.method in self.write_methods:
            return user_has_role(request.user, *self.write_roles)
        return False

    def has_object_permission(self, request, view, obj):
        if user_has_role(request.user, Profile.Role.MANAGER):
            return True
        return (
            request.method in self.object_write_methods
            and user_has_role(request.user, Profile.Role.USER)
            and obj.pengguna_id == request.user.pk
            and obj.kategori_penanganan == "Menunggu"
        )


class IsManager(BasePermission):
    def has_permission(self, request, view):
        return user_has_role(request.user, Profile.Role.MANAGER)


class CanSubmitDepositRequest(BasePermission):
    def has_permission(self, request, view):
        return (
            (request.method in SAFE_METHODS or request.method == "POST")
            and user_has_role(request.user, Profile.Role.USER)
        )


class CanDeleteDepositRequest(BasePermission):
    def has_permission(self, request, view):
        return (
            (
                request.method in SAFE_METHODS
                or request.method in ("POST", "DELETE")
            )
            and (
                user_has_role(request.user, Profile.Role.MANAGER)
                or user_has_role(request.user, Profile.Role.USER)
            )
        )

    def has_object_permission(self, request, view, obj):
        if user_has_role(request.user, Profile.Role.MANAGER):
            return True

        return (
            user_has_role(request.user, Profile.Role.USER)
            and obj.pengguna_id == request.user.pk
            and obj.kategori_penanganan == "Menunggu"
        )


class CanViewInspectionResults(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user.is_authenticated or user_has_role(user, Profile.Role.MANAGER):
            return True
        return obj.pengguna_id == user.pk
