from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Profile


class CurrentAccountPatchTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.url = reverse("accounts_api:me")
        self.user = User.objects.create_user("owner", "owner@example.com", "SandiKuat!2026",
                                             first_name="Original", last_name="Name")
        self.other = User.objects.create_user("other", "other@example.com", "SandiKuat!2026")
        self.user.profile.address = "Old address"
        self.user.profile.save()
        self.client.force_login(self.user)
        self.token = self.client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def change(self, data, token=None):
        return self.client.patch(self.url, data, format="json",
                                 HTTP_X_CSRFTOKEN=token or self.token)

    def test_single_and_combined_partial_updates(self):
        response = self.change({"first_name": "Changed"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["account"]["full_name"], "Changed Name")
        self.assertEqual(response.json()["account"]["profile"]["address"], "Old address")
        response = self.change({"last_name": "New", "email": " OWNER@EXAMPLE.COM ",
                                "phone_number": "08123", "address": "New address",
                                "avatar_url": "https://example.com/avatar.png"})
        self.assertEqual(response.status_code, 200)
        account = response.json()["account"]
        self.assertEqual(account["email"], "owner@example.com")
        self.assertEqual(account["profile"]["phone_number"], "08123")
        self.assertEqual(account["profile"]["address"], "New address")
        self.assertEqual(account["profile"]["avatar_url"], "https://example.com/avatar.png")
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Changed")
        self.assertEqual(self.user.last_name, "New")
        self.assertEqual(Profile.objects.get(user=self.user).address, "New address")
        self.assertEqual(self.other.email, "other@example.com")

    def test_clearing_fields_and_empty_patch(self):
        self.assertEqual(self.change({"phone_number": "", "address": "", "avatar_url": ""}).status_code, 200)
        before = Profile.objects.get(user=self.user).updated_at
        response = self.change({})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["account"]["profile"]["address"], "")
        self.assertEqual(Profile.objects.get(user=self.user).updated_at, before)

    def test_validation_errors_preserve_database_state(self):
        for data, field in (({"email": "OTHER@EXAMPLE.COM"}, "email"),
                            ({"avatar_url": "ftp://example.com/a"}, "avatar_url"),
                            ({"phone_number": "x" * 21}, "phone_number"),
                            ({"first_name": ["bad"]}, "first_name"),
                            ({"email": "bad"}, "email")):
            with self.subTest(field=field, data=data):
                response = self.change(data)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "validation_error")
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(User.objects.get(pk=self.user.pk).email, "owner@example.com")
        self.assertEqual(Profile.objects.get(user=self.user).address, "Old address")

    def test_protected_and_unknown_fields(self):
        for field in ("id", "user_id", "username", "role", "points", "is_active",
                      "is_staff", "is_superuser", "password", "updated_at", "profile", "unknown"):
            with self.subTest(field=field):
                response = self.change({field: "tamper"})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(User.objects.get(pk=self.user.pk).username, "owner")
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password("SandiKuat!2026"))

    def test_missing_and_invalid_csrf_and_anonymous_request(self):
        response = self.client.patch(self.url, {"address": "changed"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "csrf_failed")
        response = self.change({"address": "changed"}, "incorrect")
        self.assertEqual(response.json()["code"], "csrf_failed")
        self.assertEqual(Profile.objects.get(user=self.user).address, "Old address")
        anonymous = APIClient(enforce_csrf_checks=True)
        response = anonymous.patch(self.url, {"address": "changed"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "authentication_required")

    def test_atomic_rollback_on_profile_write_failure(self):
        with patch.object(Profile, "save", side_effect=RuntimeError("profile write failed")):
            with self.assertRaises(RuntimeError):
                self.change({"first_name": "Changed", "address": "New"})
        self.assertEqual(User.objects.get(pk=self.user.pk).first_name, "Original")
        self.assertEqual(Profile.objects.get(user=self.user).address, "Old address")

    def test_missing_profile_is_integrity_error(self):
        Profile.objects.filter(user=self.user).delete()
        response = self.change({"address": "New"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["code"], "account_integrity_error")
        self.assertFalse(Profile.objects.filter(user=self.user).exists())
