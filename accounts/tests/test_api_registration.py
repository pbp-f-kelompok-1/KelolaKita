from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Profile


class RegistrationAPITests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.url = reverse("accounts_api:register")

    def payload(self, **overrides):
        data = {"username": "api_new", "first_name": "Api", "last_name": "User",
                "email": " API@Example.com ", "password": "SandiKuat!2026",
                "password_confirmation": "SandiKuat!2026"}
        data.update(overrides)
        return data

    def token(self):
        return self.client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def post(self, data, token):
        return self.client.post(self.url, data, format="json", HTTP_X_CSRFTOKEN=token)

    def test_success_creates_safe_account_and_session(self):
        old_token = self.token()
        response = self.post(self.payload(), old_token)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.json()), {"account", "csrf_token"})
        self.assertNotEqual(response.json()["csrf_token"], old_token)
        self.assertEqual(len(response.json()["csrf_token"]), 64)
        user = User.objects.get(username="api_new")
        self.assertTrue(user.check_password("SandiKuat!2026"))
        self.assertEqual(user.email, "api@example.com")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.profile.role, Profile.Role.USER)
        self.assertEqual(user.profile.points, 0)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertEqual(response.json()["account"]["profile"]["phone_number"], "")
        self.assertNotIn("password", str(response.json()))
        self.assertNotIn("sessionid", str(response.json()))
        self.assertIn("no-store", response["Cache-Control"])

    def test_missing_and_invalid_csrf(self):
        response = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "csrf_failed")
        self.token()
        response = self.post(self.payload(), "incorrect")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "csrf_failed")
        self.assertFalse(User.objects.filter(username="api_new").exists())

    def test_validation_and_privilege_rejection(self):
        token = self.token()
        for values, field in ((self.payload(username="bad name"), "username"),
                              (self.payload(email="bad"), "email"),
                              (self.payload(password_confirmation="different"), "password_confirmation"),
                              (self.payload(role="manager"), "role")):
            with self.subTest(field=field):
                response = self.post(values, token)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "validation_error")
                self.assertIn(field, response.json()["errors"])
        values = self.payload()
        del values["password"]
        self.assertIn("password", self.post(values, token).json()["errors"])
        self.assertFalse(User.objects.filter(username="api_new").exists())

    def test_duplicate_username_and_email(self):
        User.objects.create_user("api_new", "taken@example.com", "SandiKuat!2026")
        token = self.token()
        self.assertIn("username", self.post(self.payload(), token).json()["errors"])
        response = self.post(self.payload(username="other", email="TAKEN@EXAMPLE.COM"), token)
        self.assertIn("email", response.json()["errors"])

    def test_existing_session_is_not_replaced(self):
        user = User.objects.create_user("existing", password="SandiKuat!2026")
        self.client.force_login(user)
        response = self.post(self.payload(), self.token())
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "already_authenticated")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertFalse(User.objects.filter(username="api_new").exists())

    def test_login_failure_rolls_back_user_creation(self):
        token = self.token()
        with patch("accounts.api.registration.auth_login", side_effect=RuntimeError("session failure")):
            with self.assertRaises(RuntimeError):
                self.post(self.payload(), token)
        self.assertFalse(User.objects.filter(username="api_new").exists())
