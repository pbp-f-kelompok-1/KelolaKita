from django.core.exceptions import ObjectDoesNotExist
from rest_framework import serializers

from accounts.models import Profile


class ProfileReadSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Profile.Role.choices, read_only=True)
    points = serializers.IntegerField(read_only=True)
    phone_number = serializers.CharField(read_only=True)
    address = serializers.CharField(read_only=True)
    avatar_url = serializers.CharField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class AccountReadSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    first_name = serializers.CharField(read_only=True)
    last_name = serializers.CharField(read_only=True)
    email = serializers.EmailField(read_only=True)
    full_name = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(read_only=True)
    profile = serializers.SerializerMethodField()

    def get_full_name(self, user):
        return user.get_full_name()

    def get_profile(self, user):
        try:
            profile = user.profile
        except ObjectDoesNotExist:
            # A broken account must be repaired explicitly, never during a GET.
            raise serializers.ValidationError({"profile": ["Account profile is missing."]})
        return ProfileReadSerializer(profile).data


