from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Profile
from accounts.serializers.password import PasswordChangeSerializer


CURRENT = "SandiKuat!2026"
NEW = "SandiBaru!2026"


class PasswordChangeAPITests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", "owner@example.com", CURRENT,
                                             first_name="Own")
        self.user.profile.role = Profile.Role.MANAGER
        self.user.profile.points = 12
        self.user.profile.save()
        self.client = APIClient(enforce_csrf_checks=True)
        self.url = reverse("accounts_api:password")
        self.client.force_login(self.user)
        self.token = self.client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def payload(self, **overrides):
        values = {"current_password": CURRENT, "new_password": NEW,
                  "new_password_confirmation": NEW}
        values.update(overrides)
        return values

    def change(self, data=None, token=None):
        return self.client.post(self.url, data or self.payload(), format="json",
                                HTTP_X_CSRFTOKEN=token or self.token)

    def test_success_hashes_password_and_preserves_current_session(self):
        old_session_key = self.client.session.session_key
        old_csrf_cookie = self.client.cookies["csrftoken"].value
        profile_before = Profile.objects.get(user=self.user)
        response = self.change()
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertIn("no-store", response["Cache-Control"])
        self.user.refresh_from_db()
        self.assertFalse(self.user.check_password(CURRENT))
        self.assertTrue(self.user.check_password(NEW))
        self.assertNotEqual(self.user.password, NEW)
        self.assertEqual(self.user.first_name, "Own")
        self.assertEqual(self.user.profile.role, Profile.Role.MANAGER)
        self.assertEqual(self.user.profile.points, 12)
        self.assertEqual(self.user.profile.updated_at, profile_before.updated_at)
        self.assertNotEqual(self.client.session.session_key, old_session_key)
        self.assertEqual(self.client.cookies["csrftoken"].value, old_csrf_cookie)
        self.assertEqual(self.client.get(reverse("accounts_api:me")).status_code, 200)
        self.assertEqual(self.client.patch(reverse("accounts_api:me"), {"address": "After change"},
                                           format="json", HTTP_X_CSRFTOKEN=self.token).status_code, 200)

    def test_invalid_inputs_do_not_change_password_or_session(self):
        original_hash = User.objects.get(pk=self.user.pk).password
        original_key = self.client.session.session_key
        for data, field in ((self.payload(current_password="wrong"), "current_password"),
                            (self.payload(new_password="123", new_password_confirmation="123"),
                             "new_password"),
                            (self.payload(new_password_confirmation="different"),
                             "new_password_confirmation"),
                            (self.payload(role="manager"), "role")):
            with self.subTest(field=field):
                response = self.change(data)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "validation_error")
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(User.objects.get(pk=self.user.pk).password, original_hash)
        self.assertEqual(self.client.session.session_key, original_key)
        self.assertEqual(self.client.get(reverse("accounts_api:me")).status_code, 200)

    def test_csrf_and_authentication_rejections(self):
        response = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(response.json()["code"], "csrf_failed")
        response = self.change(token="incorrect")
        self.assertEqual(response.json()["code"], "csrf_failed")
        anonymous = APIClient(enforce_csrf_checks=True)
        response = anonymous.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "authentication_required")
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password(CURRENT))

    def test_expired_and_inactive_sessions(self):
        session = self.client.session
        session.set_expiry(-1)
        session.save()
        self.assertEqual(self.change().json()["code"], "authentication_required")
        self.user.is_active = False
        self.user.save()
        self.client.force_login(self.user)
        self.assertEqual(self.change().json()["code"], "authentication_required")
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password(CURRENT))

    def test_stale_validated_hash_cannot_overwrite_newer_password(self):
        original_is_valid = PasswordChangeSerializer.is_valid

        def concurrent_change(serializer, *args, **kwargs):
            result = original_is_valid(serializer, *args, **kwargs)
            User.objects.filter(pk=self.user.pk).update(password=make_password("Competing!2026"))
            return result

        with patch.object(PasswordChangeSerializer, "is_valid", concurrent_change):
            response = self.change()
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_password", response.json()["errors"])
        user = User.objects.get(pk=self.user.pk)
        self.assertTrue(user.check_password("Competing!2026"))
        self.assertFalse(user.check_password(NEW))
