from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from rest_framework.test import APIClient


CURRENT = "SandiKuat!2026"
NEW = "SandiBaru!2026"


class PasswordSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("secured", "secured@example.com", CURRENT)
        self.other = User.objects.create_user("other", "other@example.com", CURRENT)
        self.url = reverse("accounts_api:password")

    def payload(self, **overrides):
        data = {"current_password": CURRENT, "new_password": NEW,
                "new_password_confirmation": NEW}
        data.update(overrides)
        return data

    def test_body_target_and_privilege_fields_cannot_change_accounts(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        token = client.get(reverse("accounts_api:csrf")).json()["csrf_token"]
        for field in ("user_id", "id", "username", "email", "role", "points",
                      "is_active", "is_staff", "is_superuser", "profile", "unknown"):
            with self.subTest(field=field):
                response = client.post(self.url + f"?user_id={self.other.pk}",
                                       self.payload(**{field: "tamper"}), format="json",
                                       HTTP_X_CSRFTOKEN=token)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
                self.assertNotIn(CURRENT, str(response.json()))
                self.assertNotIn(NEW, str(response.json()))
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password(CURRENT))
        self.assertTrue(User.objects.get(pk=self.other.pk).check_password(CURRENT))
        self.assertEqual(client.get(reverse("accounts_api:me")).status_code, 200)

    def test_session_hash_update_exception_rolls_back_password_write(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        token = client.get(reverse("accounts_api:csrf")).json()["csrf_token"]
        old_hash = User.objects.get(pk=self.user.pk).password
        old_session_key = client.session.session_key
        with patch("accounts.api.password.update_session_auth_hash",
                   side_effect=RuntimeError("session update failure")):
            with self.assertRaises(RuntimeError):
                client.post(self.url, self.payload(), format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(User.objects.get(pk=self.user.pk).password, old_hash)
        self.assertEqual(client.session.session_key, old_session_key)
        self.assertEqual(client.get(reverse("accounts_api:me")).status_code, 200)

    def test_website_login_session_can_change_password_and_read_profile(self):
        website = Client(enforce_csrf_checks=True)
        website.get(reverse("accounts:login"))
        token = website.cookies["csrftoken"].value
        login = website.post(reverse("accounts:login"),
                             {"username": "secured", "password": CURRENT},
                             HTTP_X_CSRFTOKEN=token)
        self.assertEqual(login.status_code, 302)
        response = website.post(self.url, data=self.payload(), content_type="application/json",
                                HTTP_X_CSRFTOKEN=website.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(website.get(reverse("accounts:profile")).status_code, 200)
        self.assertEqual(website.get(reverse("accounts_api:me")).status_code, 200)
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password(NEW))
