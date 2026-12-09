import json
import tempfile
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
from django.utils import timezone

from Location.models import Location
from education.models import Article, Distribution, Event
from education.tests import make_article, make_distribution, make_event, make_image_upload, make_location


class EducationAPITests(TestCase):
    base = "/api/education/"

    def setUp(self):
        self.staff = User.objects.create_user(
            username="staff_api",
            password="Password123!",
            is_staff=True,
            is_active=True,
        )
        self.regular = User.objects.create_user(
            username="user_api",
            password="Password123!",
            is_staff=False,
            is_active=True,
        )
        self.inactive_staff = User.objects.create_user(
            username="inactive_staff",
            password="Password123!",
            is_staff=True,
            is_active=False,
        )

    def _json_request(self, method, path, payload=None, **extra):
        body = json.dumps(payload) if payload is not None else ""
        fn = getattr(self.client, method.lower())
        return fn(path, data=body, content_type="application/json", **extra)

    def test_public_articles_and_details_exclude_unpublished_content(self):
        article = make_article()
        draft = make_article(title="Draf", is_published=False)
        future = make_article(title="Terjadwal", published_at=timezone.now() + timedelta(days=1))
        response = self.client.get(self.base + "articles/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Access-Control-Allow-Origin"], "*")
        row = response.json()["results"][0]
        self.assertEqual(row["slug"], article.slug)
        self.assertEqual(row["category"], article.category)
        self.assertIn("published_at", row)
        self.assertEqual(
            self.client.get(f"{self.base}articles/{article.slug}/").json()["body"],
            article.body,
        )
        for hidden in (draft, future):
            self.assertEqual(self.client.get(f"{self.base}articles/{hidden.slug}/").status_code, 404)
        self.assertEqual(self.client.post(self.base + "articles/").status_code, 405)

    def test_public_articles_search_and_category_filter(self):
        reduce_art = make_article(title="Kurangi Plastik Rumah Tangga", category=Article.Category.reduce)
        reuse_art = make_article(title="Pakai Ulang Tas Kain", category=Article.Category.reuse)
        make_article(title="Draf Plastik", category=Article.Category.reduce, is_published=False)
        make_article(
            title="Terjadwal Plastik",
            category=Article.Category.reduce,
            published_at=timezone.now() + timedelta(days=2),
        )

        by_query = self.client.get(self.base + "articles/", {"q": "plastik"}).json()
        self.assertEqual([row["slug"] for row in by_query["results"]], [reduce_art.slug])

        by_cat = self.client.get(self.base + "articles/", {"category": "reuse"}).json()
        self.assertEqual([row["slug"] for row in by_cat["results"]], [reuse_art.slug])

        invalid_cat = self.client.get(self.base + "articles/", {"category": "invalid"}).json()
        self.assertEqual(
            {row["slug"] for row in invalid_cat["results"]},
            {reduce_art.slug, reuse_art.slug},
        )

    def test_public_agenda_and_event_detail(self):
        location = make_location(address="Jl. Mawar No. 9", city="Depok")
        upcoming = make_event(location, description="Bawa perangkat bekas")
        draft = make_event(location, title="Draf Agenda", is_published=False)
        past = make_event(location, title="Agenda Lalu", start_at=timezone.now() - timedelta(days=1))

        events_res = self.client.get(self.base + "events/")
        self.assertEqual(events_res.status_code, 200)
        self.assertEqual([row["id"] for row in events_res.json()["results"]], [upcoming.pk])
        self.assertEqual(events_res.json()["results"][0]["location_city"], "Depok")

        upcoming_detail = self.client.get(f"{self.base}events/{upcoming.pk}/")
        self.assertEqual(upcoming_detail.status_code, 200)
        self.assertEqual(upcoming_detail.json()["description"], "Bawa perangkat bekas")
        self.assertEqual(upcoming_detail.json()["location_address"], "Jl. Mawar No. 9")
        self.assertEqual(upcoming_detail.json()["location_category"], "Panti Asuhan")

        self.assertEqual(self.client.get(f"{self.base}events/{past.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"{self.base}events/{draft.pk}/").status_code, 404)

    def test_public_distributions_stats_and_partners_endpoint(self):
        panti = make_location(name="Panti Harapan", category=Location.Category.panti_asuhan)
        komunitas = make_location(name="Komunitas Hijau", category=Location.Category.komunitas)
        make_location(name="Bank Sampah Jaya", category=Location.Category.bank_sampah)
        make_location(name="Panti Nonaktif", category=Location.Category.panti_asuhan, is_active=False)

        delivered_1 = make_distribution(
            panti,
            item_name="Buku",
            quantity=4,
            distributed_at=timezone.localdate() - timedelta(days=1),
        )
        delivered_2 = make_distribution(
            komunitas,
            item_name="Tas Kain",
            quantity=6,
            distributed_at=timezone.localdate(),
        )
        Distribution.objects.create(item_name="Masih Direncanakan", destination=panti)

        dist_json = self.client.get(self.base + "distributions/").json()
        self.assertEqual({row["id"] for row in dist_json["results"]}, {delivered_1.pk, delivered_2.pk})
        self.assertEqual(
            dist_json["stats"],
            {"total_records": 2, "total_quantity": 10, "total_destinations": 2},
        )

        partners_json = self.client.get(self.base + "partners/").json()
        self.assertEqual(
            [row["name"] for row in partners_json["results"]],
            ["Komunitas Hijau", "Panti Harapan"],
        )
        filtered = self.client.get(
            self.base + "partners/", {"category": "komunitas", "q": "hijau"}
        ).json()
        self.assertEqual([row["id"] for row in filtered["results"]], [str(komunitas.pk)])

    def test_forwarded_https_normalizes_cover_and_pagination_urls(self):
        article = make_article()
        response = self.client.get(
            self.base + "articles/",
            HTTP_X_FORWARDED_PROTO="https",
            HTTP_HOST="rafa-darussalam-kelolakita.pws.cs.ui.ac.id",
        )
        self.assertEqual(response.status_code, 200)
        cover_url = response.json()["results"][0]["cover_url"]
        self.assertTrue(cover_url.startswith("https://"), cover_url)
        detail = self.client.get(
            f"{self.base}articles/{article.slug}/",
            HTTP_X_FORWARDED_PROTO="https",
            HTTP_HOST="rafa-darussalam-kelolakita.pws.cs.ui.ac.id",
        )
        self.assertEqual(detail.status_code, 200)
        self.assertTrue(detail.json()["cover_url"].startswith("https://"))

    def test_staff_permissions_status_and_cors(self):
        anon_status = self.client.get(self.base + "staff/status/")
        self.assertEqual(anon_status.status_code, 200)
        self.assertEqual(
            anon_status.json(),
            {"authenticated": False, "is_staff": False, "username": ""},
        )

        preflight = self.client.options(
            self.base + "manage/articles/",
            HTTP_ORIGIN="http://localhost:8791",
        )
        self.assertEqual(preflight.status_code, 204)
        self.assertEqual(preflight["Access-Control-Allow-Origin"], "http://localhost:8791")
        self.assertEqual(preflight["Access-Control-Allow-Credentials"], "true")

        pages_preflight = self.client.options(
            self.base + "manage/articles/",
            HTTP_ORIGIN="https://pbp-f-kelompok-1.github.io",
        )
        self.assertEqual(pages_preflight.status_code, 204)
        self.assertEqual(
            pages_preflight["Access-Control-Allow-Origin"],
            "https://pbp-f-kelompok-1.github.io",
        )
        self.assertEqual(pages_preflight["Access-Control-Allow-Credentials"], "true")

        evil_preflight = self.client.options(
            self.base + "manage/articles/",
            HTTP_ORIGIN="https://evil.example",
        )
        self.assertNotIn("Access-Control-Allow-Origin", evil_preflight)

        protected_paths = (
            self.base + "staff/locations/",
            self.base + "manage/articles/",
            self.base + "manage/events/",
            self.base + "manage/distributions/",
        )
        for path in protected_paths:
            self.assertEqual(self.client.get(path).status_code, 403)

        self.client.force_login(self.regular)
        self.assertEqual(
            self.client.get(self.base + "staff/status/").json(),
            {"authenticated": True, "is_staff": False, "username": "user_api"},
        )
        for path in protected_paths:
            self.assertEqual(self.client.get(path).status_code, 403)

        self.client.force_login(self.inactive_staff)
        self.assertFalse(self.client.get(self.base + "staff/status/").json()["is_staff"])
        for path in protected_paths:
            self.assertEqual(self.client.get(path).status_code, 403)

        self.client.force_login(self.staff)
        staff_status = self.client.get(
            self.base + "staff/status/",
            HTTP_ORIGIN="http://127.0.0.1:8791",
        )
        self.assertEqual(
            staff_status.json(),
            {"authenticated": True, "is_staff": True, "username": "staff_api"},
        )
        self.assertEqual(staff_status["Access-Control-Allow-Origin"], "http://127.0.0.1:8791")
        self.assertEqual(staff_status["Access-Control-Allow-Credentials"], "true")

    def test_staff_locations_and_article_crud(self):
        active_panti = make_location(name="Panti Aktif", category=Location.Category.panti_asuhan)
        make_location(name="Bank Aktif", category=Location.Category.bank_sampah)
        inactive = make_location(name="Komunitas Lama", category=Location.Category.komunitas, is_active=False)

        self.client.force_login(self.staff)
        partners = self.client.get(self.base + "staff/locations/", {"scope": "partners"}).json()
        self.assertEqual([row["name"] for row in partners], ["Panti Aktif"])

        with_include = self.client.get(
            self.base + "staff/locations/",
            {"scope": "partners", "include": str(inactive.pk)},
        ).json()
        self.assertEqual({row["id"] for row in with_include}, {str(active_panti.pk), str(inactive.pk)})

        invalid_article = self._json_request(
            "post",
            self.base + "manage/articles/",
            {"title": "   ", "summary": "Ringkasan", "body": "Isi", "category": "panduan"},
        )
        self.assertEqual(invalid_article.status_code, 400)

        created = self._json_request(
            "post",
            self.base + "manage/articles/",
            {
                "title": "Draf Artikel Baru",
                "summary": "Ringkasan baru",
                "body": "Isi panduan baru.",
                "category": Article.Category.reduce,
                "is_published": False,
            },
        )
        self.assertEqual(created.status_code, 201)
        article_id = created.json()["id"]
        self.assertEqual(created.json()["slug"], "draf-artikel-baru")

        listed = self.client.get(self.base + "manage/articles/").json()
        self.assertEqual([row["id"] for row in listed["results"]], [article_id])

        patched = self._json_request(
            "patch",
            f"{self.base}manage/articles/{article_id}/",
            {"title": "Artikel Terbit", "is_published": True},
        )
        self.assertEqual(patched.status_code, 200)
        self.assertTrue(patched.json()["is_published"])

        deleted = self.client.delete(f"{self.base}manage/articles/{article_id}/")
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(Article.objects.filter(pk=article_id).exists())

    def test_staff_event_and_distribution_crud_and_validations(self):
        panti = make_location(name="Panti A", category=Location.Category.panti_asuhan)
        bank = make_location(name="Bank Sampah B", category=Location.Category.bank_sampah)
        inactive_panti = make_location(
            name="Panti Nonaktif",
            category=Location.Category.panti_asuhan,
            is_active=False,
        )

        self.client.force_login(self.staff)
        start = timezone.now() + timedelta(days=2)
        bad_time = self._json_request(
            "post",
            self.base + "manage/events/",
            {
                "title": "Agenda Salah Waktu",
                "start_at": start.isoformat(),
                "end_at": (start - timedelta(hours=1)).isoformat(),
                "location": str(panti.pk),
            },
        )
        self.assertEqual(bad_time.status_code, 400)

        bad_loc = self._json_request(
            "post",
            self.base + "manage/events/",
            {
                "title": "Agenda Nonaktif",
                "start_at": start.isoformat(),
                "location": str(inactive_panti.pk),
            },
        )
        self.assertEqual(bad_loc.status_code, 400)

        ev_res = self._json_request(
            "post",
            self.base + "manage/events/",
            {
                "title": "Agenda Bersih",
                "description": "Bersih taman",
                "start_at": start.isoformat(),
                "end_at": (start + timedelta(hours=2)).isoformat(),
                "location": str(panti.pk),
                "is_published": True,
            },
        )
        self.assertEqual(ev_res.status_code, 201)
        event_id = ev_res.json()["id"]

        legacy_event = make_event(inactive_panti, title="Agenda Lokasi Lama")
        keep_inactive = self._json_request(
            "patch",
            f"{self.base}manage/events/{legacy_event.pk}/",
            {"title": "Agenda Lokasi Lama Diubah"},
        )
        self.assertEqual(keep_inactive.status_code, 200)

        self.assertEqual(self.client.delete(f"{self.base}manage/events/{event_id}/").status_code, 204)
        self.assertFalse(Event.objects.filter(pk=event_id).exists())

        bad_dest = self._json_request(
            "post",
            self.base + "manage/distributions/",
            {
                "item_name": "Kardus",
                "quantity": 3,
                "destination": str(bank.pk),
                "status": Distribution.Status.planned,
            },
        )
        self.assertEqual(bad_dest.status_code, 400)

        bad_delivered = self._json_request(
            "post",
            self.base + "manage/distributions/",
            {
                "item_name": "Buku",
                "quantity": 0,
                "destination": str(panti.pk),
                "status": Distribution.Status.delivered,
            },
        )
        self.assertEqual(bad_delivered.status_code, 400)

        dist_res = self._json_request(
            "post",
            self.base + "manage/distributions/",
            {
                "item_name": "Seragam Sekolah",
                "description": "Kondisi baik",
                "quantity": 8,
                "destination": str(panti.pk),
                "status": Distribution.Status.delivered,
                "distributed_at": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(dist_res.status_code, 201)
        dist_id = dist_res.json()["id"]

        dist_patch = self._json_request(
            "patch",
            f"{self.base}manage/distributions/{dist_id}/",
            {"quantity": 10},
        )
        self.assertEqual(dist_patch.status_code, 200)
        self.assertEqual(dist_patch.json()["quantity"], 10)

        self.assertEqual(self.client.delete(f"{self.base}manage/distributions/{dist_id}/").status_code, 204)
        self.assertFalse(Distribution.objects.filter(pk=dist_id).exists())

    def test_location_coordinates_fallback_covers_and_staff_multipart_image_uploads(self):
        panti = make_location(
            name="Panti Koordinat",
            address="Jl. Raya Bogor No. 12",
            city="Depok",
            province="Jawa Barat",
            latitude=-6.4025,
            longitude=106.7942,
            category=Location.Category.panti_asuhan,
        )
        start = timezone.now() + timedelta(days=2)
        ev = make_event(panti, title="Agenda Fallback")
        dist = make_distribution(panti, item_name="Barang Fallback")

        ev_list = self.client.get(self.base + "events/").json()["results"]
        self.assertIn("agenda-fallback.webp", ev_list[0]["cover_url"])
        self.assertAlmostEqual(ev_list[0]["location_latitude"], -6.4025)
        self.assertAlmostEqual(ev_list[0]["location_longitude"], 106.7942)

        dist_list = self.client.get(self.base + "distributions/").json()["results"]
        self.assertIn("penyaluran-fallback.webp", dist_list[0]["cover_url"])

        self.client.force_login(self.staff)
        staff_locs = self.client.get(self.base + "staff/locations/").json()
        self.assertEqual(staff_locs[0]["address"], "Jl. Raya Bogor No. 12")
        self.assertEqual(staff_locs[0]["city"], "Depok")
        self.assertEqual(staff_locs[0]["province"], "Jawa Barat")
        self.assertAlmostEqual(staff_locs[0]["latitude"], -6.4025)
        self.assertAlmostEqual(staff_locs[0]["longitude"], 106.7942)

        bad_file = SimpleUploadedFile("not_image.txt", b"not an image", content_type="text/plain")
        bad_ev = self.client.post(
            self.base + "manage/events/",
            data={
                "title": "Agenda Foto Buruk",
                "start_at": start.isoformat(),
                "location": str(panti.pk),
                "is_published": "true",
                "image": bad_file,
            },
        )
        self.assertEqual(bad_ev.status_code, 400)

        with tempfile.TemporaryDirectory() as media_dir:
            with self.settings(MEDIA_ROOT=media_dir):
                art_res = self.client.post(
                    self.base + "manage/articles/",
                    data={
                        "title": "Artikel Dengan Foto",
                        "summary": "Ringkasan foto",
                        "body": "Isi artikel dengan foto pendukung.",
                        "category": Article.Category.panduan,
                        "is_published": "true",
                        "image": make_image_upload(name="art.png", size=(800, 450), image_format="PNG"),
                    },
                )
                self.assertEqual(art_res.status_code, 201, art_res.content)
                self.assertIn("/media/education/articles/", art_res.json()["cover_url"])

                ev_res = self.client.patch(
                    f"{self.base}manage/events/{ev.pk}/",
                    data=encode_multipart(
                        BOUNDARY,
                        {
                            "title": "Agenda Dengan Foto",
                            "image": make_image_upload(name="ev.png", size=(300, 300), image_format="PNG"),
                        },
                    ),
                    content_type=MULTIPART_CONTENT,
                )
                self.assertEqual(ev_res.status_code, 200, ev_res.content)
                self.assertIn("/media/education/events/", ev_res.json()["cover_url"])

                dist_res = self.client.post(
                    self.base + "manage/distributions/",
                    data={
                        "item_name": "Buku Bacaan Bergambar",
                        "description": "Donasi buku cerita",
                        "quantity": "6",
                        "destination": str(panti.pk),
                        "status": Distribution.Status.delivered,
                        "distributed_at": timezone.localdate().isoformat(),
                        "image": make_image_upload(name="dist.png", size=(300, 300), image_format="PNG"),
                    },
                )
                self.assertEqual(dist_res.status_code, 201, dist_res.content)
                self.assertIn("/media/education/distributions/", dist_res.json()["cover_url"])
