from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import path, reverse
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.test import APIClient

from ProjectKelolaKita.urls import urlpatterns as project_urlpatterns
from accounts.api.base import AccountAPIView


class ProtectedResource(AccountAPIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"username": request.user.username})

    def post(self, request):
        return Response({"username": request.user.username})


class DenyAll(BasePermission):
    def has_permission(self, request, view):
        return False


class ForbiddenResource(AccountAPIView):
    permission_classes = [IsAuthenticated, DenyAll]

    def get(self, request):
        return Response()


urlpatterns = [
    path("test-only/protected/", ProtectedResource.as_view()),
    path("test-only/forbidden/", ForbiddenResource.as_view()),
] + project_urlpatterns


@override_settings(ROOT_URLCONF=__name__)
class AccountLifecycleTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.csrf_url = reverse("accounts_api:csrf")
        self.register_url = reverse("accounts_api:register")
        self.login_url = reverse("accounts_api:login")
        self.logout_url = reverse("accounts_api:logout")

    def token(self):
        return self.client.get(self.csrf_url).json()["csrf_token"]

    def register_data(self):
        return {"username": "lifecycle", "first_name": "Life", "last_name": "Cycle",
                "email": "life@example.com", "password": "SandiKuat!2026",
                "password_confirmation": "SandiKuat!2026"}

    def test_registration_to_resource_to_logout(self):
        token = self.token()
        response = self.client.post(self.register_url, self.register_data(), format="json",
                                    HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get("/test-only/protected/").json()["username"], "lifecycle")
        old_token_denied = self.client.post("/test-only/protected/", {}, format="json",
                                             HTTP_X_CSRFTOKEN=token)
        self.assertEqual(old_token_denied.json()["code"], "csrf_failed")
        fresh = self.token()
        self.assertEqual(self.client.post("/test-only/protected/", {}, format="json",
                                          HTTP_X_CSRFTOKEN=fresh).status_code, 200)
        self.assertEqual(self.client.post(self.logout_url, {}, format="json",
                                          HTTP_X_CSRFTOKEN=fresh).status_code, 204)
        denied = self.client.get("/test-only/protected/")
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "authentication_required")

    def test_login_rotation_logout_and_second_account_isolation(self):
        first = User.objects.create_user("first", password="SandiKuat!2026")
        User.objects.create_user("second", password="SandiKuat!2026")
        session = self.client.session
        session["anonymous"] = True
        session.save()
        old_key = session.session_key
        token = self.token()
        old_csrf_cookie = self.client.cookies["csrftoken"].value
        first_login = self.client.post(self.login_url,
                                       {"username": "first", "password": "SandiKuat!2026"},
                                       format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(first_login.status_code, 200)
        self.assertNotEqual(self.client.session.session_key, old_key)
        self.assertNotEqual(self.client.cookies["csrftoken"].value, old_csrf_cookie)
        old_token_denied = self.client.post("/test-only/protected/", {}, format="json",
                                             HTTP_X_CSRFTOKEN=token)
        self.assertEqual(old_token_denied.json()["code"], "csrf_failed")
        fresh = first_login.json()["csrf_token"]
        self.assertEqual(self.client.post("/test-only/protected/", {}, format="json",
                                          HTTP_X_CSRFTOKEN=fresh).json()["username"], "first")
        self.assertEqual(self.client.post(self.logout_url, {}, format="json",
                                          HTTP_X_CSRFTOKEN=fresh).status_code, 204)
        second_login = self.client.post(self.login_url,
                                        {"username": "second", "password": "SandiKuat!2026"},
                                        format="json", HTTP_X_CSRFTOKEN=self.token())
        self.assertEqual(second_login.status_code, 200)
        self.assertEqual(self.client.get("/test-only/protected/").json()["username"], "second")
        self.assertEqual(User.objects.get(pk=first.pk).username, "first")

    def test_csrf_failures_leave_identity_unchanged(self):
        User.objects.create_user("first", password="SandiKuat!2026")
        credentials = {"username": "first", "password": "SandiKuat!2026"}
        no_csrf = self.client.post(self.login_url, credentials, format="json")
        self.assertEqual(no_csrf.json()["code"], "csrf_failed")
        self.token()
        wrong_csrf = self.client.post(self.login_url, credentials, format="json",
                                      HTTP_X_CSRFTOKEN="incorrect")
        self.assertEqual(wrong_csrf.json()["code"], "csrf_failed")
        self.assertNotIn("_auth_user_id", self.client.session)
        login = self.client.post(self.login_url, credentials, format="json",
                                 HTTP_X_CSRFTOKEN=self.token())
        self.assertEqual(login.status_code, 200)
        denied = self.client.post("/test-only/protected/", {}, format="json",
                                  HTTP_X_CSRFTOKEN="incorrect")
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "csrf_failed")
        self.assertEqual(int(self.client.session["_auth_user_id"]), User.objects.get(username="first").pk)

    def test_error_categories(self):
        user = User.objects.create_user("inactive", password="SandiKuat!2026", is_active=False)
        token = self.token()
        for username in ("missing", user.username):
            response = self.client.post(self.login_url,
                                        {"username": username, "password": "SandiKuat!2026"},
                                        format="json", HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["code"], "invalid_credentials")
        self.client.force_login(User.objects.create_user("active", password="SandiKuat!2026"))
        forbidden = self.client.get("/test-only/forbidden/")
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(forbidden.json()["code"], "permission_denied")
        session = self.client.session
        session.set_expiry(-1)
        session.save()
        expired = self.client.get("/test-only/protected/")
        self.assertEqual(expired.status_code, 403)
        self.assertEqual(expired.json()["code"], "authentication_required")
