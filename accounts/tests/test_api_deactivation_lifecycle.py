from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient


CURRENT = "SandiKuat!2026"


class DeactivationLifecycleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("closing", "closing@example.com", CURRENT)
        self.other = User.objects.create_user("independent", "other@example.com", CURRENT)
        self.me_url = reverse("accounts_api:me")
        self.deactivate_url = reverse("accounts_api:deactivate")

    def token(self, client):
        return client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def login(self, client, username="closing"):
        return client.post(reverse("accounts_api:login"),
                           {"username": username, "password": CURRENT}, format="json",
                           HTTP_X_CSRFTOKEN=self.token(client))

    def deactivate(self, client, token):
        return client.post(self.deactivate_url,
                           {"current_password": CURRENT, "confirm": True}, format="json",
                           HTTP_X_CSRFTOKEN=token)

    def test_old_sessions_stay_invalid_after_reactivation(self):
        first = APIClient(enforce_csrf_checks=True)
        second = APIClient(enforce_csrf_checks=True)
        other_client = APIClient(enforce_csrf_checks=True)
        first_login = self.login(first)
        self.assertEqual(self.login(second).status_code, 200)
        self.assertEqual(self.login(other_client, username="independent").status_code, 200)
        untouched_old_session = APIClient(enforce_csrf_checks=True)
        untouched_old_session.cookies.update(second.cookies)
        original_hash = User.objects.get(pk=self.user.pk).password

        response = self.deactivate(first, first_login.json()["csrf_token"])
        self.assertEqual(response.status_code, 204)
        deactivated = User.objects.get(pk=self.user.pk)
        self.assertFalse(deactivated.is_active)
        self.assertNotEqual(deactivated.password, original_hash)
        self.assertTrue(deactivated.check_password(CURRENT))
        self.assertEqual(first.get(self.me_url).json()["code"], "authentication_required")
        self.assertEqual(second.get(self.me_url).json()["code"], "authentication_required")
        self.assertEqual(other_client.get(self.me_url).status_code, 200)

        inactive_login = APIClient(enforce_csrf_checks=True)
        denied = self.login(inactive_login)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "invalid_credentials")

        # Simulates an administrator action; there is no production reactivation API.
        User.objects.filter(pk=self.user.pk).update(is_active=True)
        self.assertEqual(untouched_old_session.get(self.me_url).json()["code"],
                         "authentication_required")
        self.assertEqual(second.get(self.me_url).json()["code"], "authentication_required")
        restored = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.login(restored).status_code, 200)
        self.assertEqual(restored.get(self.me_url).json()["account"]["username"], "closing")
        self.assertEqual(other_client.get(self.me_url).status_code, 200)

    def test_old_session_cannot_write_after_deactivation(self):
        first = APIClient(enforce_csrf_checks=True)
        second = APIClient(enforce_csrf_checks=True)
        first_login = self.login(first)
        second_login = self.login(second)
        self.assertEqual(self.deactivate(first, first_login.json()["csrf_token"]).status_code, 204)
        denied = second.patch(self.me_url, {"address": "Should not write"}, format="json",
                              HTTP_X_CSRFTOKEN=second_login.json()["csrf_token"])
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "authentication_required")
        self.assertEqual(User.objects.get(pk=self.user.pk).profile.address, "")

    def test_failed_deactivation_preserves_both_sessions(self):
        first = APIClient(enforce_csrf_checks=True)
        second = APIClient(enforce_csrf_checks=True)
        first_login = self.login(first)
        self.assertEqual(self.login(second).status_code, 200)
        denied = first.post(self.deactivate_url,
                            {"current_password": CURRENT, "confirm": True}, format="json",
                            HTTP_X_CSRFTOKEN="incorrect")
        self.assertEqual(denied.json()["code"], "csrf_failed")
        denied = first.post(self.deactivate_url,
                            {"current_password": "wrong", "confirm": True}, format="json",
                            HTTP_X_CSRFTOKEN=first_login.json()["csrf_token"])
        self.assertEqual(denied.json()["code"], "validation_error")
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)
        self.assertEqual(first.get(self.me_url).status_code, 200)
        self.assertEqual(second.get(self.me_url).status_code, 200)
