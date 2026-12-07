from django.contrib.auth.models import User
from django.test import TestCase

from accounts.serializers.password import PasswordChangeSerializer


CURRENT = "SandiKuat!2026"
NEW = "SandiBaru!2026"


class PasswordChangeSerializerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("similar_user", "similar@example.com", CURRENT)

    def values(self, **overrides):
        data = {"current_password": CURRENT, "new_password": NEW,
                "new_password_confirmation": NEW}
        data.update(overrides)
        return data

    def serializer(self, data):
        return PasswordChangeSerializer(data=data, context={"user": self.user})

    def errors(self, data):
        serializer = self.serializer(data)
        self.assertFalse(serializer.is_valid())
        return serializer.errors

    def test_valid_input_is_write_only_and_preserves_whitespace(self):
        serializer = self.serializer(self.values())
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.data, {})
        self.assertTrue(all(field.write_only for field in serializer.fields.values()))
        spaced = "  SandiBaru!2026  "
        serializer = self.serializer(self.values(new_password=spaced,
                                                  new_password_confirmation=spaced))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["new_password"], spaced)

    def test_current_password_confirmation_and_unchanged_validation(self):
        self.assertIn("current_password", self.errors(self.values(current_password="wrong")))
        self.assertIn("new_password_confirmation",
                      self.errors(self.values(new_password_confirmation="different")))
        self.assertIn("new_password",
                      self.errors(self.values(new_password=CURRENT,
                                              new_password_confirmation=CURRENT)))

    def test_missing_and_invalid_types(self):
        for field in ("current_password", "new_password", "new_password_confirmation"):
            with self.subTest(field=field):
                data = self.values()
                del data[field]
                self.assertIn(field, self.errors(data))
                self.assertIn(field, self.errors(self.values(**{field: 12345})))
                self.assertIn(field, self.errors(self.values(**{field: ["wrong"]})))

    def test_password_validators(self):
        for candidate in ("123", "password", "similar_user2026"):
            with self.subTest(candidate=candidate):
                errors = self.errors(self.values(new_password=candidate,
                                                  new_password_confirmation=candidate))
                self.assertIn("new_password", errors)

    def test_unknown_and_privileged_fields(self):
        for field in ("id", "user_id", "username", "email", "role", "points",
                      "is_active", "is_staff", "is_superuser", "unknown"):
            with self.subTest(field=field):
                self.assertIn(field, self.errors(self.values(**{field: "tamper"})))
