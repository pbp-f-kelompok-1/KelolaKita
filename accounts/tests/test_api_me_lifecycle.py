from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Profile


PASSWORD = "SandiKuat!2026"


class CurrentAccountLifecycleTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.csrf_url = reverse("accounts_api:csrf")
        self.me_url = reverse("accounts_api:me")

    def token(self, client=None):
        return (client or self.client).get(self.csrf_url).json()["csrf_token"]

    def login(self, client, username):
        return client.post(reverse("accounts_api:login"),
                           {"username": username, "password": PASSWORD},
                           format="json", HTTP_X_CSRFTOKEN=self.token(client))

    def test_registration_edit_read_and_logout_lifecycle(self):
        registration = self.client.post(
            reverse("accounts_api:register"),
            {"username": "new_account", "first_name": "New", "last_name": "Account",
             "email": "new@example.com", "password": PASSWORD,
             "password_confirmation": PASSWORD},
            format="json", HTTP_X_CSRFTOKEN=self.token(),
        )
        self.assertEqual(registration.status_code, 201)
        self.assertEqual(self.client.get(self.me_url).json()["account"]["username"], "new_account")
        current_token = registration.json()["csrf_token"]
        changed = self.client.patch(self.me_url,
                                    {"first_name": "Edited", "phone_number": "08123"},
                                    format="json", HTTP_X_CSRFTOKEN=current_token)
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["account"]["full_name"], "Edited Account")
        self.assertEqual(self.client.get(self.me_url).json()["account"]["profile"]["phone_number"], "08123")
        self.assertEqual(User.objects.get(username="new_account").first_name, "Edited")
        self.assertEqual(self.client.post(reverse("accounts_api:logout"), {}, format="json",
                                          HTTP_X_CSRFTOKEN=current_token).status_code, 204)
        self.assertEqual(self.client.get(self.me_url).json()["code"], "authentication_required")
        denied = self.client.patch(self.me_url, {"address": "No"}, format="json",
                                   HTTP_X_CSRFTOKEN=current_token)
        self.assertEqual(denied.json()["code"], "authentication_required")

    def test_session_restoration_in_restarted_client(self):
        User.objects.create_user("returning", "returning@example.com", PASSWORD)
        login = self.login(self.client, "returning")
        self.assertEqual(login.status_code, 200)
        restarted = APIClient(enforce_csrf_checks=True)
        restarted.cookies.update(self.client.cookies)
        response = restarted.get(self.me_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["account"]["username"], "returning")
        self.assertEqual(response.json()["account"]["profile"]["role"], "user")

    def test_independent_sessions_and_logout_isolation(self):
        a = User.objects.create_user("session_a", "a@example.com", PASSWORD)
        b = User.objects.create_user("session_b", "b@example.com", PASSWORD)
        a_client = APIClient(enforce_csrf_checks=True)
        b_client = APIClient(enforce_csrf_checks=True)
        a_login = self.login(a_client, a.username)
        b_login = self.login(b_client, b.username)
        self.assertEqual(a_login.status_code, 200)
        self.assertEqual(b_login.status_code, 200)
        changed = a_client.patch(self.me_url, {"address": "A address"}, format="json",
                                 HTTP_X_CSRFTOKEN=a_login.json()["csrf_token"])
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(Profile.objects.get(user=b).address, "")
        self.assertEqual(b_client.get(self.me_url).json()["account"]["username"], "session_b")
        a_client.post(reverse("accounts_api:logout"), {}, format="json",
                      HTTP_X_CSRFTOKEN=a_login.json()["csrf_token"])
        self.assertEqual(a_client.get(self.me_url).status_code, 403)
        self.assertEqual(b_client.get(self.me_url).status_code, 200)

    def test_outdated_csrf_rejection_then_valid_retry(self):
        User.objects.create_user("rotated", "rotated@example.com", PASSWORD)
        old_token = self.token()
        login = self.client.post(reverse("accounts_api:login"),
                                 {"username": "rotated", "password": PASSWORD},
                                 format="json", HTTP_X_CSRFTOKEN=old_token)
        self.assertEqual(login.status_code, 200)
        denied = self.client.patch(self.me_url, {"address": "bad"}, format="json",
                                   HTTP_X_CSRFTOKEN=old_token)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "csrf_failed")
        self.assertEqual(Profile.objects.get(user__username="rotated").address, "")
        accepted = self.client.patch(self.me_url, {"address": "good"}, format="json",
                                     HTTP_X_CSRFTOKEN=login.json()["csrf_token"])
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.json()["account"]["profile"]["address"], "good")

    def test_website_session_reads_api_and_api_session_reads_website(self):
        User.objects.create_user("web_user", "web@example.com", PASSWORD,
                                 first_name="Web", last_name="User")
        website = Client(enforce_csrf_checks=True)
        website.get(reverse("accounts:login"))
        web_csrf = website.cookies["csrftoken"].value
        login = website.post(reverse("accounts:login"),
                             {"username": "web_user", "password": PASSWORD},
                             HTTP_X_CSRFTOKEN=web_csrf)
        self.assertEqual(login.status_code, 302)
        self.assertEqual(website.get(self.me_url).json()["account"]["username"], "web_user")
        profile = website.post(reverse("accounts:profile"),
                               {"first_name": "Edited", "last_name": "User", "email": "web@example.com",
                                "phone_number": "08123", "address": "Website", "avatar_url": ""},
                               HTTP_X_CSRFTOKEN=website.cookies["csrftoken"].value)
        self.assertEqual(profile.status_code, 302)
        self.assertEqual(website.get(self.me_url).json()["account"]["profile"]["address"], "Website")
        api_login = self.login(self.client, "web_user")
        self.assertEqual(api_login.status_code, 200)
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)
