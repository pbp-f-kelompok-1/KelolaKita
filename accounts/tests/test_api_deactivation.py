from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Profile
from accounts.serializers.deactivation import DeactivationSerializer
from penanganan.models import Pemeriksaan


CURRENT = "SandiKuat!2026"


class DeactivationAPITests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", "owner@example.com", CURRENT,
                                             first_name="Own")
        self.other = User.objects.create_user("other", "other@example.com", CURRENT)
        self.user.profile.points = 18
        self.user.profile.address = "Preserved"
        self.user.profile.save()
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.url = reverse("accounts_api:deactivate")
        self.token = self.client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def change(self, data=None, token=None):
        return self.client.post(self.url, data if data is not None else
                                {"current_password": CURRENT, "confirm": True},
                                format="json", HTTP_X_CSRFTOKEN=token or self.token)

    def test_success_deactivates_without_deleting_account_and_logs_out(self):
        old_hash = self.user.password
        response = self.change()
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertIn("no-store", response["Cache-Control"])
        user = User.objects.get(pk=self.user.pk)
        self.assertFalse(user.is_active)
        self.assertNotEqual(user.password, old_hash)
        self.assertTrue(user.check_password(CURRENT))
        self.assertEqual(user.first_name, "Own")
        self.assertEqual(user.profile.role, Profile.Role.USER)
        self.assertEqual(user.profile.points, 18)
        self.assertEqual(user.profile.address, "Preserved")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(reverse("accounts_api:me")).json()["code"],
                         "authentication_required")
        self.assertTrue(User.objects.get(pk=self.other.pk).is_active)

    def test_invalid_requests_do_not_deactivate_or_log_out(self):
        original_hash = self.user.password
        session_key = self.client.session.session_key
        for data, field in (({"current_password": "wrong", "confirm": True}, "current_password"),
                            ({"current_password": CURRENT, "confirm": False}, "confirm"),
                            ({"current_password": CURRENT, "confirm": "true"}, "confirm"),
                            ({"current_password": CURRENT, "confirm": True,
                              "is_active": False}, "is_active")):
            with self.subTest(field=field):
                response = self.change(data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
        user = User.objects.get(pk=self.user.pk)
        self.assertTrue(user.is_active)
        self.assertEqual(user.password, original_hash)
        self.assertEqual(self.client.session.session_key, session_key)

    def test_authentication_and_csrf_failures(self):
        response = self.client.post(self.url, {"current_password": CURRENT, "confirm": True},
                                    format="json")
        self.assertEqual(response.json()["code"], "csrf_failed")
        self.assertEqual(self.change(token="incorrect").json()["code"], "csrf_failed")
        anonymous = APIClient(enforce_csrf_checks=True)
        self.assertEqual(anonymous.post(self.url, {}, format="json").json()["code"],
                         "authentication_required")
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)

    def test_privileged_account_is_denied(self):
        self.user.profile.role = Profile.Role.MANAGER
        self.user.profile.save()
        response = self.change()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "account_closure_not_allowed")
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)

    def test_pending_submission_blocks_without_modifying_it(self):
        submission = Pemeriksaan.objects.create(
            pengguna=self.user, nama_barang="Barang tes", kategori_barang="Elektronik",
            kondisi_barang="Layak pakai", kategori_penanganan="Menunggu",
        )
        response = self.change()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "account_closure_blocked")
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)
        self.assertEqual(Pemeriksaan.objects.get(pk=submission.pk).kategori_penanganan, "Menunggu")

    def test_repeated_request_and_inactive_session_are_denied(self):
        self.assertEqual(self.change().status_code, 204)
        self.assertEqual(self.change().json()["code"], "authentication_required")
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.client.force_login(self.user)
        self.assertEqual(self.change().json()["code"], "authentication_required")

    def test_stale_password_is_rechecked(self):
        original_is_valid = DeactivationSerializer.is_valid

        def password_changed(serializer, *args, **kwargs):
            result = original_is_valid(serializer, *args, **kwargs)
            changed = User.objects.get(pk=self.user.pk)
            changed.set_password("Competing!2026")
            User.objects.filter(pk=self.user.pk).update(password=changed.password)
            return result

        with patch.object(DeactivationSerializer, "is_valid", password_changed):
            response = self.change()
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_password", response.json()["errors"])
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password("Competing!2026"))

    def test_competing_role_change_is_rechecked(self):
        original_is_valid = DeactivationSerializer.is_valid

        def role_changed(serializer, *args, **kwargs):
            result = original_is_valid(serializer, *args, **kwargs)
            Profile.objects.filter(user=self.user).update(role=Profile.Role.MANAGER)
            return result

        with patch.object(DeactivationSerializer, "is_valid", role_changed):
            response = self.change()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "account_closure_not_allowed")
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)

    def test_logout_failure_rolls_back_deactivation(self):
        old_hash = self.user.password
        with patch("accounts.api.deactivation.auth_logout", side_effect=RuntimeError("logout failed")):
            with self.assertRaises(RuntimeError):
                self.change()
        user = User.objects.get(pk=self.user.pk)
        self.assertTrue(user.is_active)
        self.assertEqual(user.password, old_hash)
