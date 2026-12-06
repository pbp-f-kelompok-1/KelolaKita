from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient


CURRENT = "SandiKuat!2026"
NEW = "SandiBaru!2026"


class PasswordLifecycleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("account", "account@example.com", CURRENT)
        self.url = reverse("accounts_api:password")
        self.me_url = reverse("accounts_api:me")

    def token(self, client):
        return client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def login(self, client, username="account", password=CURRENT, remember_me=False):
        return client.post(reverse("accounts_api:login"),
                           {"username": username, "password": password,
                            "remember_me": remember_me},
                           format="json", HTTP_X_CSRFTOKEN=self.token(client))

    def change(self, client, token, **overrides):
        data = {"current_password": CURRENT, "new_password": NEW,
                "new_password_confirmation": NEW}
        data.update(overrides)
        return client.post(self.url, data, format="json", HTTP_X_CSRFTOKEN=token)

    def test_current_session_continues_and_can_edit_then_logout(self):
        client = APIClient(enforce_csrf_checks=True)
        login = self.login(client)
        self.assertEqual(login.status_code, 200)
        self.assertEqual(client.get(self.me_url).json()["account"]["username"], "account")
        old_key = client.session.session_key
        token = login.json()["csrf_token"]
        self.assertEqual(self.change(client, token).status_code, 204)
        self.assertNotEqual(client.session.session_key, old_key)
        self.assertEqual(client.get(self.me_url).json()["account"]["username"], "account")
        patch = client.patch(self.me_url, {"address": "After rotation"}, format="json",
                             HTTP_X_CSRFTOKEN=token)
        self.assertEqual(patch.status_code, 200)
        self.assertEqual(patch.json()["account"]["profile"]["address"], "After rotation")
        self.assertEqual(client.post(reverse("accounts_api:logout"), {}, format="json",
                                     HTTP_X_CSRFTOKEN=token).status_code, 204)
        self.assertEqual(client.get(self.me_url).json()["code"], "authentication_required")

    def test_other_session_loses_authentication_and_new_password_works(self):
        first = APIClient(enforce_csrf_checks=True)
        second = APIClient(enforce_csrf_checks=True)
        first_login = self.login(first)
        self.assertEqual(self.login(second).status_code, 200)
        self.assertEqual(second.get(self.me_url).status_code, 200)
        self.assertEqual(self.change(first, first_login.json()["csrf_token"]).status_code, 204)
        self.assertEqual(first.get(self.me_url).status_code, 200)
        denied = second.get(self.me_url)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "authentication_required")
        old_login_client = APIClient(enforce_csrf_checks=True)
        old_login = self.login(old_login_client)
        self.assertEqual(old_login.json()["code"], "invalid_credentials")
        new_login = self.login(second, password=NEW)
        self.assertEqual(new_login.status_code, 200)
        self.assertEqual(second.get(self.me_url).json()["account"]["username"], "account")

    def test_other_user_and_id_parameter_are_unaffected(self):
        other = User.objects.create_user("other", "other@example.com", CURRENT)
        first = APIClient(enforce_csrf_checks=True)
        other_client = APIClient(enforce_csrf_checks=True)
        first_login = self.login(first)
        self.assertEqual(self.login(other_client, username="other").status_code, 200)
        response = first.post(self.url + f"?user_id={other.pk}",
                              {"current_password": CURRENT, "new_password": NEW,
                               "new_password_confirmation": NEW},
                              format="json", HTTP_X_CSRFTOKEN=first_login.json()["csrf_token"])
        self.assertEqual(response.status_code, 204)
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password(NEW))
        self.assertTrue(User.objects.get(pk=other.pk).check_password(CURRENT))
        self.assertEqual(other_client.get(self.me_url).json()["account"]["username"], "other")

    def test_failed_change_preserves_password_and_both_sessions(self):
        first = APIClient(enforce_csrf_checks=True)
        second = APIClient(enforce_csrf_checks=True)
        first_login = self.login(first)
        self.assertEqual(self.login(second).status_code, 200)
        before_key = first.session.session_key
        bad = self.change(first, first_login.json()["csrf_token"], current_password="wrong")
        self.assertEqual(bad.json()["code"], "validation_error")
        no_csrf = first.post(self.url, {"current_password": CURRENT,
                                         "new_password": NEW,
                                         "new_password_confirmation": NEW}, format="json")
        self.assertEqual(no_csrf.json()["code"], "csrf_failed")
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password(CURRENT))
        self.assertEqual(first.session.session_key, before_key)
        self.assertEqual(first.get(self.me_url).status_code, 200)
        self.assertEqual(second.get(self.me_url).status_code, 200)

    def test_browser_close_and_remember_me_expiry_are_preserved(self):
        for remember_me in (False, True):
            with self.subTest(remember_me=remember_me):
                username = f"expiry_{remember_me}"
                User.objects.create_user(username, password=CURRENT)
                client = APIClient(enforce_csrf_checks=True)
                login = self.login(client, username=username, remember_me=remember_me)
                self.assertEqual(login.status_code, 200)
                before = client.session.get_expire_at_browser_close()
                self.assertEqual(self.change(client, login.json()["csrf_token"]).status_code, 204)
                self.assertEqual(client.session.get_expire_at_browser_close(), before)
                if remember_me:
                    self.assertAlmostEqual(client.session.get_expiry_age(), 14 * 24 * 60 * 60, delta=10)
