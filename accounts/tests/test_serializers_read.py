from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework import serializers

from accounts.models import Profile
from accounts.serializers import AccountReadSerializer, ProfileReadSerializer


class AccountReadSerializerTests(TestCase):
    def test_complete_representation_and_sensitive_exclusion(self):
        user = User.objects.create_user("reader", "reader@example.com", "SandiKuat!2026",
                                        first_name="Nama", last_name="Lengkap")
        profile = user.profile
        profile.role = Profile.Role.PARTNER
        profile.points = 17
        profile.phone_number = "08123"
        profile.address = "Depok"
        profile.avatar_url = "https://example.com/a.png"
        profile.save()

        data = AccountReadSerializer(user).data
        self.assertEqual(set(data), {"id", "username", "first_name", "last_name", "email",
                                     "full_name", "is_active", "profile"})
        self.assertEqual(data["full_name"], "Nama Lengkap")
        self.assertEqual(data["profile"]["role"], "partner")
        self.assertEqual(data["profile"]["points"], 17)
        self.assertEqual(data["profile"]["phone_number"], "08123")
        self.assertEqual(data["profile"]["address"], "Depok")
        self.assertEqual(data["profile"]["avatar_url"], "https://example.com/a.png")
        self.assertIn("T", data["profile"]["updated_at"])
        self.assertNotIn("password", str(data))
        self.assertNotIn("is_staff", str(data))

    def test_defaults_and_no_write_capability(self):
        user = User.objects.create_user("default", password="SandiKuat!2026")
        data = AccountReadSerializer(user).data
        self.assertEqual(data["profile"]["role"], "user")
        self.assertEqual(data["profile"]["points"], 0)
        for field in ("phone_number", "address", "avatar_url"):
            self.assertEqual(data["profile"][field], "")
        self.assertEqual(data["full_name"], "")
        self.assertTrue(all(field.read_only for field in ProfileReadSerializer().fields.values()))
        serializer = AccountReadSerializer(data={"username": "attempt"})
        self.assertTrue(serializer.is_valid())
        with self.assertRaises(NotImplementedError):
            serializer.save()

    def test_missing_profile_raises_without_creating_one(self):
        user = User.objects.create_user("broken", password="SandiKuat!2026")
        Profile.objects.filter(user=user).delete()
        user = User.objects.get(pk=user.pk)
        with self.assertRaises(serializers.ValidationError):
            AccountReadSerializer(user).data
        self.assertFalse(Profile.objects.filter(user=user).exists())
