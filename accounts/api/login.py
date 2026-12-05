from django.contrib.auth import authenticate
from django.contrib.auth import login as auth_login
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.api.base import (
    AccountAPIView,
    AlreadyAuthenticated,
    InvalidCredentials,
    fresh_csrf_token,
    require_csrf,
)
from accounts.serializers.login import LoginSerializer
from accounts.serializers.read import AccountReadSerializer


class LoginView(AccountAPIView):
    permission_classes = [AllowAny]

    def post(self, request):
        require_csrf(request)
        if request.user.is_authenticated:
            raise AlreadyAuthenticated()
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        user = authenticate(
            request._request,
            username=values["username"],
            password=values["password"],
        )
        if user is None or not user.is_active:
            raise InvalidCredentials()
        auth_login(request._request, user)
        request._request.session.set_expiry(14 * 24 * 60 * 60 if values["remember_me"] else 0)
        return Response({"account": AccountReadSerializer(user).data,
                         "csrf_token": fresh_csrf_token(request)})
