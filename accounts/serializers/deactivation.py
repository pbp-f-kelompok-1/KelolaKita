from rest_framework import serializers

from accounts.serializers.common import StrictFieldsMixin
from accounts.serializers.password import PasswordTextField


class StrictConfirmationField(serializers.BooleanField):
    def run_validation(self, data=serializers.empty):
        if data is not serializers.empty and type(data) is not bool:
            raise serializers.ValidationError("A boolean value is required.")
        return super().run_validation(data)


class DeactivationSerializer(StrictFieldsMixin, serializers.Serializer):
    current_password = PasswordTextField(write_only=True, trim_whitespace=False)
    confirm = StrictConfirmationField()

    def validate_current_password(self, value):
        if not self.context["user"].check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_confirm(self, value):
        if value is not True:
            raise serializers.ValidationError("Explicit confirmation is required.")
        return value
