from django.contrib.auth import logout as auth_logout
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.api.base import AccountAPIView


class LogoutView(AccountAPIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        auth_logout(request._request)
        return Response(status=204)
