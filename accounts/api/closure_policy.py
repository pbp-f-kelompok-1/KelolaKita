from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone
from rest_framework.exceptions import APIException

from Schedule.models import Penjadwalan
from accounts.api.base import AccountIntegrityError
from accounts.models import Profile
from penanganan.models import Pemeriksaan


class SelfServiceClosureDenied(APIException):
    status_code = 403
    default_detail = "Self-service deactivation is unavailable for this account."
    default_code = "account_closure_not_allowed"


class AccountClosureBlocked(APIException):
    status_code = 409
    default_detail = "Resolve pending submissions or scheduled activity before deactivation."
    default_code = "account_closure_blocked"


def check_deactivation_eligibility(user, profile=None):
    """Conservative account policy; schedule completion has no model status."""
    if profile is None:
        try:
            profile = user.profile
        except ObjectDoesNotExist as exc:
            raise AccountIntegrityError() from exc
    role = profile.role
    if role != Profile.Role.USER or user.is_staff or user.is_superuser:
        raise SelfServiceClosureDenied()
    if Pemeriksaan.objects.filter(pengguna=user, kategori_penanganan="Menunggu").exists():
        raise AccountClosureBlocked()
    if Penjadwalan.objects.filter(barang__pengguna=user,
                                  tanggal__gte=timezone.localdate()).exists():
        raise AccountClosureBlocked()
