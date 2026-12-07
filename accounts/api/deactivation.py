from django.contrib.auth import logout as auth_logout
from django.contrib.auth.models import User
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import NotAuthenticated
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.api.base import AccountAPIView, AccountIntegrityError
from accounts.api.closure_policy import check_deactivation_eligibility
from accounts.models import Profile
from accounts.serializers.deactivation import DeactivationSerializer


class DeactivationView(AccountAPIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = DeactivationSerializer(data=request.data, context={"user": request.user})
        serializer.is_valid(raise_exception=True)
        password = serializer.validated_data["current_password"]
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)
            if not user.is_active:
                raise NotAuthenticated()
            if not user.check_password(password):
                raise serializers.ValidationError(
                    {"current_password": ["Current password is no longer valid."]}
                )
            try:
                profile = Profile.objects.select_for_update().get(user=user)
            except Profile.DoesNotExist as exc:
                raise AccountIntegrityError() from exc
            check_deactivation_eligibility(user, profile=profile)
            previous_hash = user.password
            # A fresh salt invalidates older session auth hashes after reactivation.
            user.set_password(password)
            changed = User.objects.filter(pk=user.pk, password=previous_hash,
                                          is_active=True).update(
                is_active=False, password=user.password
            )
            if not changed:
                raise serializers.ValidationError(
                    {"current_password": ["Account credentials changed; retry the request."]}
                )
            auth_logout(request._request)
        return Response(status=204)
