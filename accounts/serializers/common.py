from django.contrib.auth.models import User
from rest_framework import serializers


class StrictFieldsMixin:
    """Reject ignored input, especially server-owned account fields."""

    def to_internal_value(self, data):
        if not isinstance(data, dict):
            return super().to_internal_value(data)
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({name: ["This field is not allowed."] for name in sorted(unknown)})
        return super().to_internal_value(data)


class EmailValidationMixin:
    def validate_email(self, value):
        email = value.strip().lower()
        users = User.objects.filter(email__iexact=email)
        if self.instance is not None:
            users = users.exclude(pk=self.instance.pk)
        if users.exists():
            raise serializers.ValidationError("Email ini sudah digunakan oleh akun lain.")
        return email


