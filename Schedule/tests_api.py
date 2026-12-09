"""Test API REST jadwal (`/api/v1/jadwal/`) untuk klien KelolaKita mobile."""

import datetime
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from Location.models import Location
from penanganan.models import FotoBarang, Pemeriksaan
from Schedule.models import Penjadwalan
from Schedule.views import SESSION_QUOTAS


def _day(offset):
    return datetime.date.today() + datetime.timedelta(days=offset)


def _aware(day, hour):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, 0)))


def _location(name="Bank Sampah Sejahtera", is_active=True):
    return Location.objects.create(
        name=name,
        description="desc",
        address="Jl. Mawar",
        contact_person="08123456789",
        open_hours="08.00-16.00",
        province="DKI Jakarta",
        city="Jakarta",
        latitude=Decimal("-6.200000"),
        longitude=Decimal("106.800000"),
        is_active=is_active,
    )


def _item(user, name="Botol plastik", kategori="Recycle"):
    return Pemeriksaan.objects.create(
        pengguna=user,
        nama_barang=name,
        kategori_barang="Plastik",
        kondisi_barang="Layak pakai",
        kategori_penanganan=kategori,
    )


def _booking(items, day, sesi="pagi", **extra):
    fields = dict(
        metode=Penjadwalan.Metode.kurir,
        tanggal=day,
        sesi=sesi,
        nama_penerima="Budi",
        nomor_hp="08123456789",
        alamat_penjemputan="Jl. Melati No. 5",
    )
    fields.update(extra)
    booking = Penjadwalan.objects.create(**fields)
    booking.barang.set(items)
    return booking


class JadwalAPITestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("budi", password="SandiKuat!2026")
        self.other = User.objects.create_user("sari", password="SandiKuat!2026")
        self.client = APIClient()
        self.client.force_login(self.user)
        self.location = _location()
        self.inactive_location = _location("Titik Tutup", is_active=False)
        self.item = _item(self.user)
        self.pending_item = _item(self.user, "Baju bekas", kategori="Menunggu")
        self.other_item = _item(self.other, "Kardus milik Sari")
        self.list_url = reverse("schedule_api:list")
        self.options_url = reverse("schedule_api:options")

    def detail_url(self, booking):
        return reverse("schedule_api:detail", args=[booking.pk])

    def payload(self, **overrides):
        data = {
            "barang": [str(self.item.pk)],
            "metode": "kurir",
            "tanggal": _day(3).isoformat(),
            "sesi": "pagi",
            "nama_penerima": "Budi Santoso",
            "nomor_hp": "0812-3456-789",
            "alamat_penjemputan": "Jl. Melati No. 5",
            "notes": "Pagar hijau",
        }
        data.update(overrides)
        return data


class JadwalAuthTests(JadwalAPITestBase):
    def test_anonymous_requests_use_account_error_envelope(self):
        anonymous = APIClient()
        for url in (self.list_url, self.options_url):
            response = anonymous.get(url)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["code"], "authentication_required")

    def test_unsafe_request_requires_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(self.list_url, self.payload(), format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "csrf_failed")
        self.assertFalse(Penjadwalan.objects.exists())

    def test_create_succeeds_with_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        token = client.get(reverse("accounts_api:csrf")).json()["csrf_token"]
        response = client.post(self.list_url, self.payload(), format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 201)

    def test_responses_are_not_cached(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response["Cache-Control"], "no-store")


class JadwalOptionsTests(JadwalAPITestBase):
    def test_offers_only_own_inspected_unscheduled_items_and_active_locations(self):
        scheduled = _item(self.user, "Sudah dijadwalkan")
        _booking([scheduled], _day(4))

        data = self.client.get(self.options_url).json()

        self.assertEqual([b["id"] for b in data["barang"]], [str(self.item.pk)])
        self.assertEqual([loc["id"] for loc in data["lokasi_mitra"]], [str(self.location.pk)])
        self.assertEqual([m["value"] for m in data["metode"]], ["kurir", "titik"])
        self.assertEqual([s["value"] for s in data["sesi"]], ["pagi", "siang"])
        self.assertEqual(len(data["tanggal"]), 30)
        self.assertEqual(data["kuota_per_sesi"], SESSION_QUOTAS)
        self.assertEqual(data["batas_ubah_jam"], 12)
        self.assertIsNone(data["jadwal"])

    def test_reports_remaining_quota_per_date_and_session(self):
        day = _day(4)
        _booking([_item(self.other, "A")], day, "siang")
        _booking([_item(self.other, "B")], day, "siang")

        dates = {d["iso"]: d for d in self.client.get(self.options_url).json()["tanggal"]}

        self.assertEqual(dates[day.isoformat()]["sesi"]["siang"], {"sisa": 3, "lewat": False})
        self.assertEqual(dates[day.isoformat()]["sesi"]["pagi"]["sisa"], 5)

    def test_marks_sessions_already_over_today(self):
        with patch("django.utils.timezone.now", return_value=_aware(_day(0), 12)):
            today = self.client.get(self.options_url).json()["tanggal"][0]
        self.assertTrue(today["sesi"]["pagi"]["lewat"])
        self.assertFalse(today["sesi"]["siang"]["lewat"])

    def test_edit_mode_includes_booked_items_and_frees_own_slot(self):
        day = _day(5)
        booking = _booking([self.item], day, "pagi")
        for index in range(SESSION_QUOTAS["pagi"] - 1):
            _booking([_item(self.other, f"Penuh {index}")], day, "pagi")

        data = self.client.get(self.options_url, {"jadwal": booking.pk}).json()

        self.assertIn(str(self.item.pk), [b["id"] for b in data["barang"]])
        dates = {d["iso"]: d for d in data["tanggal"]}
        self.assertEqual(dates[day.isoformat()]["sesi"]["pagi"]["sisa"], 1)
        self.assertEqual(data["jadwal"]["id"], booking.pk)

    def test_edit_mode_rejects_foreign_or_invalid_booking(self):
        foreign = _booking([self.other_item], _day(5))
        response = self.client.get(self.options_url, {"jadwal": foreign.pk})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "not_found")

        response = self.client.get(self.options_url, {"jadwal": "abc"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("jadwal", response.json()["errors"])


class JadwalCreateTests(JadwalAPITestBase):
    def test_creates_courier_pickup(self):
        response = self.client.post(
            self.list_url,
            self.payload(alamat_latitude=-6.36123456789, alamat_longitude=106.82765432101),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        jadwal = response.json()["jadwal"]
        self.assertEqual(jadwal["metode"], "kurir")
        self.assertEqual(jadwal["metode_label"], "Dijemput kurir")
        self.assertEqual(jadwal["sesi_waktu"], "08.00–11.30")
        self.assertEqual(jadwal["nomor_hp"], "08123456789")
        self.assertEqual(jadwal["alamat_latitude"], -6.361235)
        self.assertEqual(jadwal["alamat_longitude"], 106.827654)
        self.assertIsNone(jadwal["lokasi_mitra"])
        self.assertEqual(jadwal["status"], "terjadwal")
        self.assertTrue(jadwal["can_edit"])
        self.assertEqual([b["id"] for b in jadwal["barang"]], [str(self.item.pk)])
        booking = Penjadwalan.objects.get()
        self.assertEqual(list(booking.barang.all()), [self.item])

    def test_self_delivery_clears_address_fields(self):
        response = self.client.post(
            self.list_url,
            self.payload(metode="titik", lokasi_mitra=str(self.location.pk), alamat_latitude=-6.2),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        jadwal = response.json()["jadwal"]
        self.assertEqual(jadwal["alamat_penjemputan"], "")
        self.assertIsNone(jadwal["alamat_latitude"])
        self.assertEqual(jadwal["lokasi_mitra"]["id"], str(self.location.pk))

    def assertFieldError(self, payload, field):
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, 400, response.content)
        body = response.json()
        self.assertEqual(body["code"], "validation_error")
        self.assertIn(field, body["errors"])
        self.assertFalse(Penjadwalan.objects.exists())

    def test_courier_requires_address(self):
        self.assertFieldError(self.payload(alamat_penjemputan="   "), "alamat_penjemputan")

    def test_self_delivery_requires_active_location(self):
        self.assertFieldError(self.payload(metode="titik"), "lokasi_mitra")
        self.assertFieldError(
            self.payload(metode="titik", lokasi_mitra=str(self.inactive_location.pk)), "lokasi_mitra",
        )

    def test_rejects_items_that_cannot_be_scheduled(self):
        self.assertFieldError(self.payload(barang=[]), "barang")
        self.assertFieldError(self.payload(barang=[str(self.pending_item.pk)]), "barang")
        self.assertFieldError(self.payload(barang=[str(self.other_item.pk)]), "barang")
        self.assertFieldError(self.payload(barang=["bukan-uuid"]), "barang")

    def test_rejects_already_scheduled_item(self):
        _booking([self.item], _day(4))
        response = self.client.post(self.list_url, self.payload(), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("barang", response.json()["errors"])

    def test_rejects_invalid_phone_date_and_choices(self):
        self.assertFieldError(self.payload(nomor_hp="07123"), "nomor_hp")
        self.assertFieldError(self.payload(tanggal=_day(-1).isoformat()), "tanggal")
        self.assertFieldError(self.payload(tanggal=_day(30).isoformat()), "tanggal")
        self.assertFieldError(self.payload(sesi="malam"), "sesi")
        self.assertFieldError(self.payload(metode="drone"), "metode")
        self.assertFieldError(self.payload(alamat_latitude=91), "alamat_latitude")

    def test_rejects_full_session(self):
        day = _day(3)
        for index in range(SESSION_QUOTAS["pagi"]):
            _booking([_item(self.other, f"Penuh {index}")], day, "pagi")

        response = self.client.post(self.list_url, self.payload(tanggal=day.isoformat()), format="json")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "session_full")
        self.assertFalse(Penjadwalan.objects.filter(barang=self.item).exists())

    def test_rejects_session_already_over_today(self):
        with patch("django.utils.timezone.now", return_value=_aware(_day(0), 12)):
            response = self.client.post(
                self.list_url, self.payload(tanggal=_day(0).isoformat(), sesi="pagi"), format="json",
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("sesi", response.json()["errors"])

    def test_rejects_malformed_json(self):
        response = self.client.generic("POST", self.list_url, "{rusak", content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "malformed_request")


class JadwalListTests(JadwalAPITestBase):
    def test_lists_only_own_bookings_with_status(self):
        upcoming = _booking([self.item], _day(3))
        finished = _booking([_item(self.user, "Lama")], _day(-2))
        _booking([self.other_item], _day(3))

        body = self.client.get(self.list_url).json()

        statuses = {row["id"]: (row["status"], row["can_cancel"]) for row in body["jadwal"]}
        self.assertEqual(statuses, {upcoming.pk: ("terjadwal", True), finished.pk: ("selesai", False)})
        self.assertEqual(body["filter_status"], "")

    def test_filters_by_status_group(self):
        upcoming = _booking([self.item], _day(3))
        _booking([_item(self.user, "Lama")], _day(-2))

        body = self.client.get(self.list_url, {"status": "terjadwal"}).json()
        self.assertEqual([row["id"] for row in body["jadwal"]], [upcoming.pk])
        self.assertEqual(body["filter_status"], "terjadwal")

        ignored = self.client.get(self.list_url, {"status": "acak"}).json()
        self.assertEqual(len(ignored["jadwal"]), 2)
        self.assertEqual(ignored["filter_status"], "")

    def test_booking_inside_cutoff_is_locked(self):
        day = _day(2)
        booking = _booking([self.item], day)
        with patch("django.utils.timezone.now", return_value=_aware(day, 2)):
            row = self.client.get(self.detail_url(booking)).json()["jadwal"]
        self.assertEqual(row["status"], "terkunci")
        self.assertFalse(row["can_edit"])


class JadwalDetailTests(JadwalAPITestBase):
    def setUp(self):
        super().setUp()
        self.booking = _booking([self.item], _day(5))

    def test_foreign_booking_is_not_found(self):
        foreign = _booking([self.other_item], _day(5))
        for method in ("get", "patch", "put", "delete"):
            response = getattr(self.client, method)(self.detail_url(foreign), {}, format="json")
            self.assertEqual(response.status_code, 404, method)
            self.assertEqual(response.json()["code"], "not_found")
        self.assertTrue(Penjadwalan.objects.filter(pk=foreign.pk).exists())

    def test_patch_updates_only_given_fields(self):
        response = self.client.patch(
            self.detail_url(self.booking), {"sesi": "siang", "notes": "Telepon dulu"}, format="json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.sesi, "siang")
        self.assertEqual(self.booking.notes, "Telepon dulu")
        self.assertEqual(self.booking.alamat_penjemputan, "Jl. Melati No. 5")

    def test_patch_switching_to_self_delivery_requires_location(self):
        response = self.client.patch(self.detail_url(self.booking), {"metode": "titik"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("lokasi_mitra", response.json()["errors"])

        response = self.client.patch(
            self.detail_url(self.booking),
            {"metode": "titik", "lokasi_mitra": str(self.location.pk)},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.alamat_penjemputan, "")
        self.assertEqual(self.booking.lokasi_mitra, self.location)

    def test_put_can_swap_items(self):
        new_item = _item(self.user, "Kaleng")
        response = self.client.put(
            self.detail_url(self.booking),
            self.payload(barang=[str(new_item.pk)], tanggal=self.booking.tanggal.isoformat()),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(list(self.booking.barang.all()), [new_item])

    def test_keeping_own_slot_in_full_session_is_allowed(self):
        for index in range(SESSION_QUOTAS["pagi"] - 1):
            _booking([_item(self.other, f"Penuh {index}")], self.booking.tanggal, "pagi")
        response = self.client.patch(self.detail_url(self.booking), {"notes": "Ubah"}, format="json")
        self.assertEqual(response.status_code, 200)

    def test_moving_to_full_session_is_rejected(self):
        for index in range(SESSION_QUOTAS["siang"]):
            _booking([_item(self.other, f"Penuh {index}")], self.booking.tanggal, "siang")
        response = self.client.patch(self.detail_url(self.booking), {"sesi": "siang"}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "session_full")

    def test_changes_after_cutoff_are_rejected(self):
        locked_time = _aware(self.booking.tanggal, 2)
        with patch("django.utils.timezone.now", return_value=locked_time):
            patch_response = self.client.patch(self.detail_url(self.booking), {"notes": "x"}, format="json")
            delete_response = self.client.delete(self.detail_url(self.booking))
            options_response = self.client.get(self.options_url, {"jadwal": self.booking.pk})
        for response in (patch_response, delete_response, options_response):
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json()["code"], "change_window_closed")
        self.assertIn("pembatalan", delete_response.json()["detail"])
        self.assertTrue(Penjadwalan.objects.filter(pk=self.booking.pk).exists())

    def test_delete_cancels_and_frees_items(self):
        response = self.client.delete(self.detail_url(self.booking))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Penjadwalan.objects.filter(pk=self.booking.pk).exists())
        offered = [b["id"] for b in self.client.get(self.options_url).json()["barang"]]
        self.assertIn(str(self.item.pk), offered)

    def test_unsupported_method_uses_error_envelope(self):
        response = self.client.post(self.detail_url(self.booking), {}, format="json")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["code"], "method_not_allowed")


_TINY_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00"
    b"\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


def _photo(item, name):
    return FotoBarang.objects.create(
        pemeriksaan=item,
        gambar=SimpleUploadedFile(name, _TINY_GIF, content_type="image/gif"),
    )


class JadwalFotoBarangTests(JadwalAPITestBase):
    """`foto_url` pada barang berasal dari FotoBarang milik Pemeriksaan."""

    def setUp(self):
        super().setUp()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)

    def options_item(self, item):
        data = self.client.get(self.options_url).json()
        return next(b for b in data["barang"] if b["id"] == str(item.pk))

    def test_item_without_photo_has_null_foto_url(self):
        self.assertIsNone(self.options_item(self.item)["foto_url"])

    def test_options_offer_absolute_url_of_first_uploaded_photo(self):
        _photo(self.item, "pertama.gif")
        _photo(self.item, "kedua.gif")

        url = self.options_item(self.item)["foto_url"]

        self.assertTrue(url.startswith("http://testserver/media/static/img/pertama"), url)
        self.assertTrue(url.endswith(".gif"), url)

    def test_booking_representations_include_foto_url(self):
        _photo(self.item, "botol.gif")
        booking = _booking([self.item], _day(4))

        listed = self.client.get(self.list_url).json()["jadwal"][0]["barang"][0]
        detailed = self.client.get(self.detail_url(booking)).json()["jadwal"]["barang"][0]

        self.assertIn("/media/static/img/botol", listed["foto_url"])
        self.assertEqual(listed["foto_url"], detailed["foto_url"])

    def test_edit_options_keep_foto_url_of_booked_items(self):
        _photo(self.item, "botol.gif")
        booking = _booking([self.item], _day(4))

        data = self.client.get(self.options_url, {"jadwal": booking.pk}).json()

        self.assertIn("/media/static/img/botol", data["barang"][0]["foto_url"])
        self.assertIn("/media/static/img/botol", data["jadwal"]["barang"][0]["foto_url"])

    def test_photo_lookup_does_not_add_queries_per_item(self):
        def count_queries():
            with CaptureQueriesContext(connection) as queries:
                self.client.get(self.options_url)
                self.client.get(self.list_url)
            return len(queries)

        _photo(self.item, "satu.gif")
        _booking([self.item], _day(4))
        baseline = count_queries()

        for index in range(3):
            extra = _item(self.user, f"Barang {index}")
            _photo(extra, f"foto{index}.gif")
            _photo(extra, f"lain{index}.gif")
            _booking([extra], _day(5 + index))

        self.assertEqual(count_queries(), baseline)
