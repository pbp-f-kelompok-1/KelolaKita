from django.core.exceptions import ObjectDoesNotExist
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.api.base import AccountAPIView, AccountIntegrityError
from accounts.serializers.read import AccountReadSerializer


class CurrentAccountView(AccountAPIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            request.user.profile
        except ObjectDoesNotExist as exc:
            raise AccountIntegrityError() from exc
        return Response({"account": AccountReadSerializer(request.user).data})
