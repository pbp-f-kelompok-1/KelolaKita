from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient


ORIGINAL = "SandiKuat!2026"
REPLACEMENT = "SandiBaru!2026"


class CompleteAccountAPILifecycleTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.csrf_url = reverse("accounts_api:csrf")
        self.register_url = reverse("accounts_api:register")
        self.login_url = reverse("accounts_api:login")
        self.logout_url = reverse("accounts_api:logout")
        self.me_url = reverse("accounts_api:me")
        self.password_url = reverse("accounts_api:password")
        self.deactivate_url = reverse("accounts_api:deactivate")

    def token(self, client):
        response = client.get(self.csrf_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("csrftoken", client.cookies)
        return response.json()["csrf_token"]

    def login(self, client, password):
        return client.post(self.login_url,
                           {"username": "complete_user", "password": password},
                           format="json", HTTP_X_CSRFTOKEN=self.token(client))

    def test_all_endpoints_in_one_session_lifecycle(self):
        bootstrap = self.token(self.client)
        registration = self.client.post(
            self.register_url,
            {"username": "complete_user", "first_name": "Complete",
             "last_name": "User", "email": "complete@example.com",
             "password": ORIGINAL, "password_confirmation": ORIGINAL},
            format="json", HTTP_X_CSRFTOKEN=bootstrap,
        )
        self.assertEqual(registration.status_code, 201)
        self.assertEqual(set(registration.json()), {"account", "csrf_token"})
        self.assertNotEqual(registration.json()["csrf_token"], bootstrap)
        self.assertIn("sessionid", self.client.cookies)
        account = registration.json()["account"]
        user_id = account["id"]
        self.assertEqual(account["username"], "complete_user")
        self.assertEqual(account["profile"]["role"], "user")
        self.assertNotIn("password", account)
        token = registration.json()["csrf_token"]

        self.assertEqual(self.client.get(self.me_url).json(), {"account": account})
        stale_csrf = self.client.patch(self.me_url, {"address": "Rejected"},
                                       format="json", HTTP_X_CSRFTOKEN=bootstrap)
        self.assertEqual(stale_csrf.status_code, 403)
        self.assertEqual(stale_csrf.json()["code"], "csrf_failed")
        updated = self.client.patch(self.me_url,
                                    {"first_name": "Updated", "phone_number": "08123"},
                                    format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(set(updated.json()), {"account"})
        self.assertEqual(updated.json()["account"]["profile"]["phone_number"], "08123")
        user = User.objects.get(pk=user_id)
        self.assertEqual(user.first_name, "Updated")
        self.assertEqual(user.profile.address, "")

        logout = self.client.post(self.logout_url, {}, format="json",
                                  HTTP_X_CSRFTOKEN=token)
        self.assertEqual(logout.status_code, 204)
        self.assertEqual(logout.content, b"")
        self.assertEqual(self.client.get(self.me_url).json()["code"],
                         "authentication_required")

        login = self.login(self.client, ORIGINAL)
        self.assertEqual(login.status_code, 200)
        self.assertEqual(set(login.json()), {"account", "csrf_token"})
        self.assertEqual(login.json()["account"]["id"], user_id)
        token = login.json()["csrf_token"]
        previous = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.login(previous, ORIGINAL).status_code, 200)
        old_session_key = self.client.session.session_key
        change = self.client.post(
            self.password_url,
            {"current_password": ORIGINAL, "new_password": REPLACEMENT,
             "new_password_confirmation": REPLACEMENT},
            format="json", HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(change.status_code, 204)
        self.assertEqual(change.content, b"")
        self.assertNotEqual(self.client.session.session_key, old_session_key)
        self.assertEqual(self.client.get(self.me_url).json()["account"]["id"], user_id)
        self.assertEqual(previous.get(self.me_url).json()["code"],
                         "authentication_required")
        old_login = self.login(APIClient(enforce_csrf_checks=True), ORIGINAL)
        self.assertEqual(old_login.status_code, 403)
        self.assertEqual(old_login.json()["code"], "invalid_credentials")

        self.assertEqual(self.client.post(self.logout_url, {}, format="json",
                                          HTTP_X_CSRFTOKEN=token).status_code, 204)
        renewed = self.login(self.client, REPLACEMENT)
        self.assertEqual(renewed.status_code, 200)
        token = renewed.json()["csrf_token"]
        other_session = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.login(other_session, REPLACEMENT).status_code, 200)
        closure = self.client.post(self.deactivate_url,
                                   {"current_password": REPLACEMENT, "confirm": True},
                                   format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(closure.status_code, 204)
        self.assertEqual(closure.content, b"")
        for client in (self.client, other_session):
            denied = client.get(self.me_url)
            self.assertEqual(denied.status_code, 403)
            self.assertEqual(denied.json()["code"], "authentication_required")
        inactive_login = self.login(APIClient(enforce_csrf_checks=True), REPLACEMENT)
        self.assertEqual(inactive_login.status_code, 403)
        self.assertEqual(inactive_login.json()["code"], "invalid_credentials")
        preserved = User.objects.get(pk=user_id)
        self.assertFalse(preserved.is_active)
        self.assertEqual(preserved.first_name, "Updated")
        self.assertEqual(preserved.profile.phone_number, "08123")
