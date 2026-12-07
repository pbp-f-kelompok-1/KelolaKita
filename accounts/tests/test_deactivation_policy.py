from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from Schedule.models import Penjadwalan
from accounts.api.closure_policy import (
    AccountClosureBlocked,
    SelfServiceClosureDenied,
    check_deactivation_eligibility,
)
from accounts.models import Profile
from penanganan.models import Pemeriksaan


class DeactivationPolicyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ordinary", password="SandiKuat!2026")
        self.other = User.objects.create_user("other", password="SandiKuat!2026")

    def submission(self, user, category="Menunggu"):
        return Pemeriksaan.objects.create(
            pengguna=user, nama_barang="Barang sintetis", kategori_barang="Elektronik",
            kondisi_barang="Layak pakai", kategori_penanganan=category,
        )

    def schedule(self, submission, date):
        schedule = Penjadwalan.objects.create(
            metode=Penjadwalan.Metode.kurir, tanggal=date,
            sesi=Penjadwalan.Sesi.pagi, nama_penerima="Pengguna Tes",
            nomor_hp="08123456789", alamat_penjemputan="Alamat tes",
        )
        schedule.barang.add(submission)
        return schedule

    def test_ordinary_account_without_outstanding_items_is_eligible(self):
        self.assertIsNone(check_deactivation_eligibility(self.user))
        self.submission(self.other)
        self.assertIsNone(check_deactivation_eligibility(self.user))

    def test_privileged_roles_and_admin_flags_are_denied(self):
        for role in (Profile.Role.MANAGER, Profile.Role.PARTNER):
            with self.subTest(role=role):
                self.user.profile.role = role
                self.user.profile.save()
                with self.assertRaises(SelfServiceClosureDenied):
                    check_deactivation_eligibility(self.user)
        self.user.profile.role = Profile.Role.USER
        self.user.profile.save()
        for field in ("is_staff", "is_superuser"):
            with self.subTest(field=field):
                setattr(self.user, field, True)
                with self.assertRaises(SelfServiceClosureDenied):
                    check_deactivation_eligibility(self.user)
                setattr(self.user, field, False)

    def test_pending_submission_blocks_closure_without_mutation(self):
        submission = self.submission(self.user)
        with self.assertRaises(AccountClosureBlocked):
            check_deactivation_eligibility(self.user)
        self.assertEqual(Pemeriksaan.objects.get(pk=submission.pk).kategori_penanganan, "Menunggu")
        self.assertTrue(User.objects.get(pk=self.user.pk).is_active)

    def test_future_schedule_blocks_but_past_schedule_does_not(self):
        submission = self.submission(self.user, category="Recycle")
        today = timezone.localdate()
        future = self.schedule(submission, today + timedelta(days=1))
        with self.assertRaises(AccountClosureBlocked):
            check_deactivation_eligibility(self.user)
        future.tanggal = today - timedelta(days=1)
        future.save(update_fields=["tanggal"])
        self.assertIsNone(check_deactivation_eligibility(self.user))
        self.assertTrue(Penjadwalan.objects.filter(pk=future.pk).exists())

    def test_other_users_pending_records_do_not_block(self):
        pending = self.submission(self.other)
        self.schedule(pending, timezone.localdate() + timedelta(days=1))
        self.assertIsNone(check_deactivation_eligibility(self.user))
