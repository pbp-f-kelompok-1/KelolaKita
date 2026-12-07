from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from Schedule.models import Penjadwalan
from penanganan.models import FotoBarang, Pemeriksaan


CURRENT = "SandiKuat!2026"


class DeactivationRecordPreservationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", "owner@example.com", CURRENT,
                                             first_name="Preserved")
        self.other = User.objects.create_user("other", "other@example.com", CURRENT)
        self.user.profile.points = 39
        self.user.profile.phone_number = "08123456789"
        self.user.profile.save()
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.token = self.client.get(reverse("accounts_api:csrf")).json()["csrf_token"]

    def submission(self, owner, category):
        return Pemeriksaan.objects.create(
            pengguna=owner, nama_barang="Barang sintetis", kategori_barang="Elektronik",
            kondisi_barang="Layak pakai", kategori_penanganan=category,
            catatan_tambahan="Riwayat harus tetap ada",
        )

    def schedule(self, submission, date):
        record = Penjadwalan.objects.create(
            metode=Penjadwalan.Metode.kurir, tanggal=date,
            sesi=Penjadwalan.Sesi.pagi, nama_penerima="Pengguna Tes",
            nomor_hp="08123456789", alamat_penjemputan="Alamat tes",
        )
        record.barang.add(submission)
        return record

    def deactivate(self):
        return self.client.post(reverse("accounts_api:deactivate"),
                                {"current_password": CURRENT, "confirm": True},
                                format="json", HTTP_X_CSRFTOKEN=self.token)

    def test_success_preserves_user_profile_submission_photo_and_schedule_rows(self):
        submission = self.submission(self.user, "Reuse")
        # Store a synthetic path only; this test does not write a media file.
        photo = FotoBarang.objects.create(pemeriksaan=submission,
                                          gambar="static/img/synthetic-test.jpg")
        schedule = self.schedule(submission, timezone.localdate() - timedelta(days=2))
        other_submission = self.submission(self.other, "Recycle")
        response = self.deactivate()
        self.assertEqual(response.status_code, 204)

        user = User.objects.get(pk=self.user.pk)
        self.assertFalse(user.is_active)
        self.assertEqual(user.first_name, "Preserved")
        self.assertEqual(user.profile.points, 39)
        self.assertEqual(user.profile.phone_number, "08123456789")
        preserved = Pemeriksaan.objects.get(pk=submission.pk)
        self.assertEqual(preserved.pengguna_id, user.pk)
        self.assertEqual(preserved.kategori_penanganan, "Reuse")
        self.assertEqual(preserved.catatan_tambahan, "Riwayat harus tetap ada")
        self.assertEqual(FotoBarang.objects.get(pk=photo.pk).pemeriksaan_id, submission.pk)
        self.assertEqual(FotoBarang.objects.get(pk=photo.pk).gambar.name,
                         "static/img/synthetic-test.jpg")
        self.assertTrue(Penjadwalan.objects.filter(pk=schedule.pk).exists())
        self.assertTrue(Penjadwalan.objects.get(pk=schedule.pk).barang.filter(pk=submission.pk).exists())
        self.assertTrue(User.objects.get(pk=self.other.pk).is_active)
        self.assertTrue(Pemeriksaan.objects.filter(pk=other_submission.pk).exists())

    def test_denied_pending_submission_preserves_all_related_rows(self):
        submission = self.submission(self.user, "Menunggu")
        photo = FotoBarang.objects.create(pemeriksaan=submission,
                                          gambar="static/img/pending-test.jpg")
        response = self.deactivate()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "account_closure_blocked")
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)
        self.assertTrue(Pemeriksaan.objects.filter(pk=submission.pk).exists())
        self.assertTrue(FotoBarang.objects.filter(pk=photo.pk).exists())

    def test_future_schedule_blocks_without_cancelling_or_unlinking_it(self):
        submission = self.submission(self.user, "Reduce")
        schedule = self.schedule(submission, timezone.localdate() + timedelta(days=2))
        response = self.deactivate()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "account_closure_blocked")
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)
        self.assertEqual(Penjadwalan.objects.get(pk=schedule.pk).tanggal,
                         timezone.localdate() + timedelta(days=2))
        self.assertTrue(Penjadwalan.objects.get(pk=schedule.pk).barang.filter(pk=submission.pk).exists())
