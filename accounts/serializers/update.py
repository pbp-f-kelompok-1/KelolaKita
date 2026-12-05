from urllib.parse import urlsplit

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from rest_framework import serializers

from accounts.serializers.common import EmailValidationMixin, StrictFieldsMixin
from accounts.serializers.read import AccountReadSerializer


class ProfileUpdateSerializer(StrictFieldsMixin, EmailValidationMixin, serializers.Serializer):
    first_name = serializers.CharField(max_length=150, required=False)
    last_name = serializers.CharField(max_length=150, required=False)
    email = serializers.EmailField(max_length=254, required=False)
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True)
    avatar_url = serializers.URLField(max_length=200, required=False, allow_blank=True)

    def validate_avatar_url(self, value):
        if value and urlsplit(value).scheme.lower() not in ("http", "https"):
            raise serializers.ValidationError("Use an HTTP or HTTPS URL.")
        return value

    def update(self, instance, validated_data):
        try:
            profile = instance.profile
        except ObjectDoesNotExist as exc:
            raise serializers.ValidationError({"profile": ["Account profile is missing."]}) from exc
        with transaction.atomic():
            user_fields = []
            profile_fields = []
            for name, value in validated_data.items():
                target = instance if name in ("first_name", "last_name", "email") else profile
                setattr(target, name, value)
                (user_fields if target is instance else profile_fields).append(name)
            if user_fields:
                instance.save(update_fields=user_fields)
            if profile_fields:
                profile.save(update_fields=profile_fields + ["updated_at"])
        return instance

    def to_representation(self, instance):
        return AccountReadSerializer(instance).data
