from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers

from accounts.serializers.common import EmailValidationMixin, StrictFieldsMixin
from accounts.serializers.read import AccountReadSerializer


class RegistrationSerializer(StrictFieldsMixin, EmailValidationMixin, serializers.Serializer):
    username = serializers.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_confirmation = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return value

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirmation"]:
            raise serializers.ValidationError({"password_confirmation": ["Passwords do not match."]})
        candidate = User(username=attrs["username"], first_name=attrs["first_name"],
                         last_name=attrs["last_name"], email=attrs["email"])
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    def create(self, validated_data):
        values = {key: validated_data[key] for key in ("username", "first_name", "last_name", "email")}
        try:
            with transaction.atomic():
                # The post_save signal creates the default profile in this transaction.
                return User.objects.create_user(**values, password=validated_data["password"])
        except IntegrityError as exc:
            if User.objects.filter(username=values["username"]).exists():
                raise serializers.ValidationError({"username": ["A user with that username already exists."]}) from exc
            raise

    def to_representation(self, instance):
        return AccountReadSerializer(instance).data


