from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.api.base import AccountAPIView, fresh_csrf_token


class CsrfBootstrapView(AccountAPIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrf_token": fresh_csrf_token(request)})
