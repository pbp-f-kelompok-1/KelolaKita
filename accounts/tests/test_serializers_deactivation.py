from django.contrib.auth.models import User
from django.test import TestCase

from accounts.serializers.deactivation import DeactivationSerializer


CURRENT = "SandiKuat!2026"


class DeactivationSerializerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("deactivate_user", password=CURRENT)

    def serializer(self, data):
        return DeactivationSerializer(data=data, context={"user": self.user})

    def errors(self, data):
        serializer = self.serializer(data)
        self.assertFalse(serializer.is_valid())
        return serializer.errors

    def test_valid_confirmation_and_write_only_password(self):
        serializer = self.serializer({"current_password": CURRENT, "confirm": True})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.data, {"confirm": True})
        self.assertTrue(serializer.fields["current_password"].write_only)
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)

    def test_password_whitespace_is_preserved(self):
        spaced = "  SandiKuat!2026  "
        self.user.set_password(spaced)
        self.user.save(update_fields=["password"])
        serializer = self.serializer({"current_password": spaced, "confirm": True})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["current_password"], spaced)

    def test_missing_wrong_and_invalid_password_types(self):
        self.assertIn("current_password", self.errors({"confirm": True}))
        self.assertIn("current_password", self.errors({"current_password": "wrong", "confirm": True}))
        for value in (123, ["bad"], None):
            with self.subTest(value=value):
                self.assertIn("current_password", self.errors({"current_password": value,
                                                                 "confirm": True}))
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)

    def test_confirmation_must_be_explicit_true_boolean(self):
        self.assertIn("confirm", self.errors({"current_password": CURRENT}))
        for value in (False, "true", 1, None, []):
            with self.subTest(value=value):
                self.assertIn("confirm", self.errors({"current_password": CURRENT,
                                                      "confirm": value}))

    def test_unknown_identity_and_privileged_fields(self):
        for field in ("id", "user_id", "role", "points", "is_staff", "is_superuser",
                      "is_active", "username", "unknown"):
            with self.subTest(field=field):
                self.assertIn(field, self.errors({"current_password": CURRENT,
                                                  "confirm": True, field: "tamper"}))
