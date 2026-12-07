from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient


class CsrfBootstrapTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.url = reverse("accounts_api:csrf")

    def test_anonymous_bootstrap_sets_cookie_and_returns_masked_token(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"csrf_token"})
        self.assertEqual(len(response.json()["csrf_token"]), 64)
        self.assertIn("csrftoken", response.cookies)
        self.assertNotIn("sessionid", response.cookies)
        self.assertNotIn("session", str(response.json()).lower())
        self.assertIn("no-store", response["Cache-Control"])

    def test_authenticated_bootstrap(self):
        user = User.objects.create_user("csrf_user", password="SandiKuat!2026")
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["csrf_token"]), 64)
        self.assertIn("csrftoken", response.cookies)

    def test_unsupported_method_is_json(self):
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["code"], "method_not_allowed")
        self.assertIn("no-store", response["Cache-Control"])
