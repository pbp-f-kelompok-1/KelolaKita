from django.core.exceptions import ObjectDoesNotExist
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.api.base import AccountAPIView, AccountIntegrityError
from accounts.serializers.read import AccountReadSerializer
from accounts.serializers.update import ProfileUpdateSerializer


class CurrentAccountView(AccountAPIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        self.ensure_profile(request.user)
        return Response({"account": AccountReadSerializer(request.user).data})

    def patch(self, request):
        self.ensure_profile(request.user)
        serializer = ProfileUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response({"account": AccountReadSerializer(user).data})

    @staticmethod
    def ensure_profile(user):
        try:
            user.profile
        except ObjectDoesNotExist as exc:
            raise AccountIntegrityError() from exc
