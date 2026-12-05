from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Profile


class CurrentAccountSecurityTests(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("account_a", "a@example.com", "SandiKuat!2026")
        self.b = User.objects.create_user("account_b", "b@example.com", "SandiKuat!2026")
        self.a.profile.role = Profile.Role.MANAGER
        self.a.profile.points = 27
        self.a.profile.save()
        self.url = reverse("accounts_api:me")
        self.a_client = APIClient(enforce_csrf_checks=True)
        self.b_client = APIClient(enforce_csrf_checks=True)
        self.a_client.force_login(self.a)
        self.b_client.force_login(self.b)
        self.a_token = self.a_client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def test_query_identity_cannot_select_or_update_other_account(self):
        selected = self.a_client.get(self.url, {"id": self.b.pk, "user_id": self.b.pk})
        self.assertEqual(selected.json()["account"]["id"], self.a.pk)
        response = self.a_client.patch(self.url + f"?user_id={self.b.pk}",
                                       {"address": "A only"}, format="json",
                                       HTTP_X_CSRFTOKEN=self.a_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["account"]["id"], self.a.pk)
        self.assertEqual(Profile.objects.get(user=self.a).address, "A only")
        self.assertEqual(Profile.objects.get(user=self.b).address, "")
        self.assertEqual(self.b_client.get(self.url).json()["account"]["id"], self.b.pk)

    def test_body_identity_and_privilege_tampering_leave_state_unchanged(self):
        for field, value in (("user_id", self.b.pk), ("id", self.b.pk),
                             ("profile", {"role": "partner"}), ("role", "partner"),
                             ("points", 10000), ("is_staff", True),
                             ("is_superuser", True), ("is_active", False),
                             ("password", "attacker"), ("unknown", "value")):
            with self.subTest(field=field):
                response = self.a_client.patch(self.url, {"address": "corrupt", field: value},
                                               format="json", HTTP_X_CSRFTOKEN=self.a_token)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
        self.a.refresh_from_db()
        self.assertEqual(self.a.profile.address, "")
        self.assertEqual(self.a.profile.role, Profile.Role.MANAGER)
        self.assertEqual(self.a.profile.points, 27)
        self.assertFalse(self.a.is_staff)
        self.assertTrue(self.a.check_password("SandiKuat!2026"))
        self.assertEqual(Profile.objects.get(user=self.b).address, "")

    def test_missing_csrf_and_invalidated_session_cannot_write(self):
        denied = self.a_client.patch(self.url, {"address": "corrupt"}, format="json")
        self.assertEqual(denied.json()["code"], "csrf_failed")
        self.assertEqual(Profile.objects.get(user=self.a).address, "")
        logout = self.a_client.post(reverse("accounts_api:logout"), {}, format="json",
                                    HTTP_X_CSRFTOKEN=self.a_token)
        self.assertEqual(logout.status_code, 204)
        denied = self.a_client.patch(self.url, {"address": "corrupt"}, format="json",
                                     HTTP_X_CSRFTOKEN=self.a_token)
        self.assertEqual(denied.json()["code"], "authentication_required")
        self.assertEqual(Profile.objects.get(user=self.a).address, "")
        self.assertEqual(self.b_client.get(self.url).status_code, 200)

    def test_successful_patch_preserves_authentication_identity(self):
        response = self.a_client.patch(self.url, {"first_name": "Changed"}, format="json",
                                       HTTP_X_CSRFTOKEN=self.a_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(self.a_client.session["_auth_user_id"]), self.a.pk)
        self.assertEqual(response.json()["account"]["id"], self.a.pk)
        self.assertNotIn("sessionid", str(response.json()))
        self.assertNotIn("password", str(response.json()))
