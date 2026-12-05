from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient


class LogoutAPITests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.user = User.objects.create_user("logout_user", password="SandiKuat!2026")
        self.url = reverse("accounts_api:logout")

    def sign_in(self, client=None, user=None):
        client = client or self.client
        user = user or self.user
        client.force_login(user)
        token = client.get(reverse("accounts_api:csrf")).json()["csrf_token"]
        return client, token

    def test_logout_invalidates_current_session_only(self):
        other = User.objects.create_user("other_user", password="SandiKuat!2026")
        other_client, _ = self.sign_in(APIClient(enforce_csrf_checks=True), other)
        client, token = self.sign_in()
        old_session_key = client.session.session_key
        response = client.post(self.url, {}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertNotIn("_auth_user_id", client.session)
        self.assertNotEqual(client.session.session_key, old_session_key)
        self.assertNotEqual(client.get(reverse("accounts:profile")).status_code, 200)
        self.assertEqual(other_client.get(reverse("accounts:profile")).status_code, 200)
        repeated = client.post(self.url, {}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(repeated.status_code, 403)
        self.assertEqual(repeated.json()["code"], "authentication_required")

    def test_missing_and_invalid_csrf(self):
        client, token = self.sign_in()
        for headers in ({}, {"HTTP_X_CSRFTOKEN": "incorrect"}):
            response = client.post(self.url, {}, format="json", **headers)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["code"], "csrf_failed")
            self.assertEqual(int(client.session["_auth_user_id"]), self.user.pk)
        self.assertEqual(client.post(self.url, {}, format="json", HTTP_X_CSRFTOKEN=token).status_code, 204)

    def test_anonymous_and_expired_session(self):
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "authentication_required")
        client, token = self.sign_in()
        session = client.session
        session.set_expiry(-1)
        session.save()
        response = client.post(self.url, {}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "authentication_required")
