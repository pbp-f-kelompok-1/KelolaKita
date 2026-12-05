from django.contrib.auth import login as auth_login
from django.db import transaction
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.api.base import AccountAPIView, AlreadyAuthenticated, fresh_csrf_token, require_csrf
from accounts.serializers.read import AccountReadSerializer
from accounts.serializers.registration import RegistrationSerializer


class RegistrationView(AccountAPIView):
    permission_classes = [AllowAny]

    def post(self, request):
        require_csrf(request)
        if request.user.is_authenticated:
            raise AlreadyAuthenticated()
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user = serializer.save()
            # Keep creation and login together if session setup raises an error.
            auth_login(request._request, user)
            account = AccountReadSerializer(user).data
            csrf_token = fresh_csrf_token(request)
        return Response({"account": account, "csrf_token": csrf_token}, status=201)
