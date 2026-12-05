from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient


class LoginAPITests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.url = reverse("accounts_api:login")
        self.user = User.objects.create_user("login_user", "login@example.com", "SandiKuat!2026")

    def token(self):
        return self.client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def post(self, data, token):
        return self.client.post(self.url, data, format="json", HTTP_X_CSRFTOKEN=token)

    def credentials(self, **overrides):
        data = {"username": "login_user", "password": "SandiKuat!2026"}
        data.update(overrides)
        return data

    def test_login_rotates_session_and_csrf_and_exposes_safe_account(self):
        anonymous_session = self.client.session
        anonymous_session["marker"] = "test"
        anonymous_session.save()
        old_session_key = anonymous_session.session_key
        old_token = self.token()
        old_csrf_cookie = self.client.cookies["csrftoken"].value
        response = self.post(self.credentials(), old_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
        self.assertNotEqual(self.client.session.session_key, old_session_key)
        self.assertNotEqual(self.client.cookies["csrftoken"].value, old_csrf_cookie)
        self.assertEqual(len(response.json()["csrf_token"]), 64)
        self.assertEqual(response.json()["account"]["username"], "login_user")
        self.assertNotIn("password", str(response.json()))
        self.assertNotIn("sessionid", str(response.json()))
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)

    def test_remember_me_uses_fourteen_days(self):
        response = self.post(self.credentials(remember_me=True), self.token())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.assertAlmostEqual(self.client.session.get_expiry_age(), 14 * 24 * 60 * 60, delta=10)

    def test_invalid_and_inactive_credentials_are_indistinguishable(self):
        token = self.token()
        self.user.is_active = False
        self.user.save()
        responses = [self.post(self.credentials(username="missing"), token),
                     self.post(self.credentials(password="wrong"), token),
                     self.post(self.credentials(), token)]
        for response in responses:
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["code"], "invalid_credentials")
            self.assertEqual(response.json()["detail"], "Invalid username or password.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_missing_bad_types_and_malformed_json(self):
        token = self.token()
        response = self.post({"username": "login_user"}, token)
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.json()["errors"])
        response = self.post(["wrong type"], token)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "validation_error")
        response = self.client.post(self.url, data="{", content_type="application/json",
                                    HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "malformed_request")

    def test_csrf_and_existing_session(self):
        response = self.client.post(self.url, self.credentials(), format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "csrf_failed")
        token = self.token()
        response = self.post(self.credentials(), "incorrect")
        self.assertEqual(response.json()["code"], "csrf_failed")
        response = self.post(self.credentials(), token)
        self.assertEqual(response.status_code, 200)
        second_token = response.json()["csrf_token"]
        response = self.post(self.credentials(), second_token)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "already_authenticated")
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
