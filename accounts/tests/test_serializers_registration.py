from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from accounts.models import Profile
from accounts.serializers.registration import RegistrationSerializer


class RegistrationSerializerTests(TestCase):
    def data(self, **overrides):
        values = {"username": "new_user", "first_name": "Nama", "last_name": "Baru",
                  "email": " New@Example.com ", "password": "SandiKuat!2026",
                  "password_confirmation": "SandiKuat!2026"}
        values.update(overrides)
        return values

    def test_create_hashes_password_and_uses_signal_defaults(self):
        serializer = RegistrationSerializer(data=self.data())
        self.assertTrue(serializer.is_valid(), serializer.errors)
        user = serializer.save()
        self.assertTrue(user.check_password("SandiKuat!2026"))
        self.assertEqual(user.email, "new@example.com")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertEqual(Profile.objects.filter(user=user).count(), 1)
        self.assertEqual(user.profile.role, Profile.Role.USER)
        self.assertEqual(user.profile.points, 0)
        self.assertNotIn("password", serializer.data)

    def test_duplicate_username_and_case_insensitive_email(self):
        User.objects.create_user("new_user", "taken@example.com", "SandiKuat!2026")
        self.assertIn("username", self._errors(self.data()))
        self.assertIn("email", self._errors(self.data(username="other", email="TAKEN@EXAMPLE.COM")))

    def _errors(self, data):
        serializer = RegistrationSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        return serializer.errors

    def test_invalid_and_missing_inputs(self):
        for values, field in ((self.data(email="bad"), "email"),
                              (self.data(username="bad user"), "username"),
                              (self.data(password="123", password_confirmation="123"), "password"),
                              (self.data(password_confirmation="different"), "password_confirmation"),
                              (self.data(first_name=""), "first_name"),
                              (self.data(last_name=""), "last_name"),
                              (self.data(username="x" * 151), "username"),
                              (self.data(email="a" * 250 + "@example.com"), "email")):
            with self.subTest(field=field, values=values):
                self.assertIn(field, self._errors(values))
        values = self.data()
        del values["password"]
        self.assertIn("password", self._errors(values))

    def test_unknown_and_privileged_fields_are_rejected(self):
        for field in ("role", "points", "is_staff", "is_superuser", "is_active", "unknown"):
            with self.subTest(field=field):
                self.assertIn(field, self._errors(self.data(**{field: True})))

    def test_signal_failure_rolls_back_user_creation(self):
        with patch("accounts.signals.Profile.objects.get_or_create", side_effect=RuntimeError("profile failure")):
            serializer = RegistrationSerializer(data=self.data())
            self.assertTrue(serializer.is_valid(), serializer.errors)
            with self.assertRaises(RuntimeError):
                serializer.save()
        self.assertFalse(User.objects.filter(username="new_user").exists())
