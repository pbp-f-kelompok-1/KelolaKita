from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Profile


class CurrentAccountReadTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.url = reverse("accounts_api:me")
        self.user = User.objects.create_user("owner", "owner@example.com", "SandiKuat!2026",
                                             first_name="Own", last_name="Account")

    def test_authenticated_account_shape_defaults_and_no_mutation(self):
        self.client.force_login(self.user)
        before = self.user.profile.updated_at
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"account"})
        account = response.json()["account"]
        self.assertEqual(set(account), {"id", "username", "first_name", "last_name", "email",
                                        "full_name", "is_active", "profile"})
        self.assertEqual(account["id"], self.user.pk)
        self.assertEqual(account["full_name"], "Own Account")
        self.assertEqual(account["profile"]["role"], "user")
        self.assertEqual(account["profile"]["points"], 0)
        for field in ("phone_number", "address", "avatar_url"):
            self.assertEqual(account["profile"][field], "")
        self.assertIn("T", account["profile"]["updated_at"])
        self.assertNotIn("password", str(response.json()))
        self.assertNotIn("sessionid", str(response.json()))
        self.assertNotIn("is_staff", str(response.json()))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(Profile.objects.get(user=self.user).updated_at, before)
        self.assertEqual(Profile.objects.filter(user=self.user).count(), 1)

    def test_role_points_and_account_isolation(self):
        other = User.objects.create_user("other", "other@example.com", "SandiKuat!2026")
        self.user.profile.role = Profile.Role.MANAGER
        self.user.profile.points = 42
        self.user.profile.save()
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"user_id": other.pk})
        self.assertEqual(response.json()["account"]["username"], "owner")
        self.assertEqual(response.json()["account"]["profile"]["role"], "manager")
        self.assertEqual(response.json()["account"]["profile"]["points"], 42)
        other_client = APIClient(enforce_csrf_checks=True)
        other_client.force_login(other)
        self.assertEqual(other_client.get(self.url).json()["account"]["username"], "other")

    def test_anonymous_expired_and_inactive_sessions(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "authentication_required")
        self.client.force_login(self.user)
        session = self.client.session
        session.set_expiry(-1)
        session.save()
        self.assertEqual(self.client.get(self.url).json()["code"], "authentication_required")
        self.user.is_active = False
        self.user.save()
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).json()["code"], "authentication_required")

    def test_missing_profile_returns_generic_error_without_creation(self):
        self.client.force_login(self.user)
        Profile.objects.filter(user=self.user).delete()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"code": "account_integrity_error",
                                           "detail": "Account data is unavailable."})
        self.assertFalse(Profile.objects.filter(user=self.user).exists())
