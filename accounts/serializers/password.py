from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts.serializers.common import StrictFieldsMixin


class PasswordTextField(serializers.CharField):
    def run_validation(self, data=serializers.empty):
        if data is not serializers.empty and not isinstance(data, str):
            raise serializers.ValidationError("A text value is required.")
        return super().run_validation(data)


class PasswordChangeSerializer(StrictFieldsMixin, serializers.Serializer):
    current_password = PasswordTextField(write_only=True, trim_whitespace=False)
    new_password = PasswordTextField(write_only=True, trim_whitespace=False)
    new_password_confirmation = PasswordTextField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        user = self.context["user"]
        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError({"current_password": ["Current password is incorrect."]})
        if attrs["new_password"] != attrs["new_password_confirmation"]:
            raise serializers.ValidationError({"new_password_confirmation": ["Passwords do not match."]})
        if attrs["new_password"] == attrs["current_password"]:
            raise serializers.ValidationError({"new_password": ["Choose a different password."]})
        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": exc.messages}) from exc
        return attrs
