from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.models import User
from django.db import transaction
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.api.base import AccountAPIView
from accounts.serializers.password import PasswordChangeSerializer


class PasswordChangeView(AccountAPIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        serializer = PasswordChangeSerializer(data=request.data, context={"user": user})
        serializer.is_valid(raise_exception=True)
        previous_hash = user.password
        user.set_password(serializer.validated_data["new_password"])
        with transaction.atomic():
            # Compare-and-swap prevents a stale request from replacing a newer hash.
            changed = User.objects.filter(pk=user.pk, password=previous_hash).update(
                password=user.password
            )
            if not changed:
                raise serializers.ValidationError(
                    {"current_password": ["Current password is no longer valid."]}
                )
            update_session_auth_hash(request._request, user)
        return Response(status=204)
