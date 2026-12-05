from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from accounts.models import Profile
from accounts.serializers.update import ProfileUpdateSerializer


class ProfileUpdateSerializerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", "owner@example.com", "SandiKuat!2026",
                                             first_name="Original", last_name="Name")
        self.other = User.objects.create_user("other", "other@example.com", "SandiKuat!2026")
        self.user.profile.address = "Old address"
        self.user.profile.save()

    def update(self, values):
        serializer = ProfileUpdateSerializer(self.user, data=values, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        return serializer.save()

    def errors(self, values):
        serializer = ProfileUpdateSerializer(self.user, data=values, partial=True)
        self.assertFalse(serializer.is_valid())
        return serializer.errors

    def test_partial_and_multiple_fields_preserve_omitted_fields(self):
        self.update({"first_name": "Changed", "phone_number": "08123", "address": "New address",
                     "email": " OWNER@EXAMPLE.COM "})
        self.user.refresh_from_db()
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.first_name, "Changed")
        self.assertEqual(self.user.last_name, "Name")
        self.assertEqual(self.user.email, "owner@example.com")
        self.assertEqual(self.user.profile.address, "New address")
        self.assertEqual(self.user.profile.phone_number, "08123")
        self.assertEqual(self.other.email, "other@example.com")

    def test_optional_fields_can_be_cleared(self):
        self.update({"address": "", "phone_number": "", "avatar_url": ""})
        self.assertEqual(self.user.profile.address, "")

    def test_validation_and_protected_fields(self):
        for values, field in (({"email": "OTHER@EXAMPLE.COM"}, "email"),
                              ({"avatar_url": "not-a-url"}, "avatar_url"),
                              ({"avatar_url": "ftp://example.com/a"}, "avatar_url"),
                              ({"phone_number": "1" * 21}, "phone_number"),
                              ({"first_name": "x" * 151}, "first_name"),
                              ({"last_name": ""}, "last_name"),
                              ({"email": ""}, "email")):
            with self.subTest(field=field, values=values):
                self.assertIn(field, self.errors(values))
        for field in ("id", "username", "role", "points", "is_staff", "is_superuser",
                      "is_active", "password", "updated_at", "unsupported"):
            with self.subTest(field=field):
                self.assertIn(field, self.errors({field: "tamper"}))

    def test_profile_write_failure_rolls_back_user_update(self):
        with patch.object(Profile, "save", side_effect=RuntimeError("write failure")):
            serializer = ProfileUpdateSerializer(self.user,
                                                 data={"first_name": "Changed", "address": "New"},
                                                 partial=True)
            self.assertTrue(serializer.is_valid(), serializer.errors)
            with self.assertRaises(RuntimeError):
                serializer.save()
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Original")
        self.assertEqual(Profile.objects.get(user=self.user).address, "Old address")
