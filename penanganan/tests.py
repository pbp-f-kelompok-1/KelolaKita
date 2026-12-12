import json
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth.models import AnonymousUser, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import Profile
from penanganan.forms import EditPengajuanForm, PengajuanForm
from penanganan.models import FotoBarang, Pemeriksaan
from penanganan.permissions import (
    CanAccessSubmissionApi,
    CanDeleteDepositRequest,
    CanSubmitDepositRequest,
    CanViewInspectionResults,
    IsManager,
    user_has_role,
)


class PengajuanFormTests(TestCase):
    def test_condition_radio_choices_do_not_include_blank_option(self):
        for form_class in (PengajuanForm, EditPengajuanForm):
            with self.subTest(form=form_class.__name__):
                choices = list(form_class().fields["kondisi_barang"].choices)

                self.assertEqual(choices, Pemeriksaan.PILIHAN_KONDISI)
                self.assertNotIn(("", "---------"), choices)


class AnonymousPenangananApiTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(username="api_warga")
        self.submission = Pemeriksaan.objects.create(
            pengguna=user,
            nama_barang="Barang API",
            kategori_barang="Elektronik",
            kondisi_barang="Layak pakai",
        )
        self.list_url = reverse("penanganan_api:api_v1_pengajuan_list")
        self.detail_url = reverse(
            "penanganan_api:api_v1_pengajuan_detail",
            args=[self.submission.pk],
        )

    def test_anonymous_user_cannot_read_list_or_detail(self):
        list_response = self.client.get(self.list_url)
        detail_response = self.client.get(self.detail_url)

        self.assertEqual(list_response.status_code, 403)
        self.assertEqual(detail_response.status_code, 403)

    def test_anonymous_user_cannot_write_to_list_or_detail(self):
        self.assertEqual(self.client.post(self.list_url).status_code, 403)
        for method in (self.client.put, self.client.patch, self.client.delete):
            with self.subTest(method=method.__name__):
                self.assertEqual(method(self.detail_url).status_code, 403)

        self.assertTrue(
            Pemeriksaan.objects.filter(pk=self.submission.pk).exists()
        )

    def test_non_managers_only_read_their_own_submissions(self):
        all_submission_ids = {str(self.submission.pk)}

        for role in (Profile.Role.USER, Profile.Role.PARTNER):
            with self.subTest(role=role):
                account = User.objects.create_user(
                    username=f"api_{role.value}"
                )
                account.profile.role = role
                account.profile.save()
                own_submission = Pemeriksaan.objects.create(
                    pengguna=account,
                    nama_barang=f"Barang {role.value}",
                    kategori_barang="Elektronik",
                    kondisi_barang="Layak pakai",
                )
                all_submission_ids.add(str(own_submission.pk))
                own_detail_url = reverse(
                    "penanganan_api:api_v1_pengajuan_detail",
                    args=[own_submission.pk],
                )
                self.client.force_login(account)

                list_response = self.client.get(self.list_url)
                own_detail_response = self.client.get(own_detail_url)
                foreign_detail_response = self.client.get(self.detail_url)

                self.assertEqual(list_response.status_code, 200)
                self.assertEqual(
                    {item["id"] for item in list_response.json()},
                    {str(own_submission.pk)},
                )
                self.assertEqual(own_detail_response.status_code, 200)
                self.assertEqual(foreign_detail_response.status_code, 404)

        manager = User.objects.create_user(username="api_manager")
        manager.profile.role = Profile.Role.MANAGER
        manager.profile.save()
        self.client.force_login(manager)

        list_response = self.client.get(self.list_url)
        detail_response = self.client.get(self.detail_url)

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in list_response.json()},
            all_submission_ids,
        )
        self.assertEqual(detail_response.status_code, 200)

    def test_authenticated_user_without_profile_is_denied(self):
        account = User.objects.create_user(username="api_no_profile")
        self.client.force_login(account)
        account.profile.delete()

        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_users_and_managers_can_create_through_the_api(self):
        payload = {
            "nama_barang": "Barang baru",
            "kategori_barang": "Elektronik",
            "kondisi_barang": "Layak pakai",
        }

        for role in (Profile.Role.USER, Profile.Role.PARTNER):
            account = User.objects.create_user(
                username=f"api_writer_{role.value}"
            )
            account.profile.role = role
            account.profile.save()
            self.client.force_login(account)

            with self.subTest(role=role, method="POST"):
                response = self.client.post(self.list_url, payload)
                self.assertEqual(
                    response.status_code,
                    201 if role == Profile.Role.USER else 403,
                )
                if role == Profile.Role.USER:
                    self.assertEqual(
                        response.json()["pengguna"],
                        account.pk,
                    )

        manager = User.objects.create_user(username="api_manager_writer")
        manager.profile.role = Profile.Role.MANAGER
        manager.profile.save()
        self.client.force_login(manager)

        self.assertEqual(
            self.client.post(self.list_url, payload).status_code,
            201,
        )
        self.assertEqual(
            self.client.put(
                self.detail_url,
                data=json.dumps(payload),
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.patch(
                self.detail_url,
                data=json.dumps({"nama_barang": "Barang diperbarui"}),
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(self.client.delete(self.detail_url).status_code, 204)

    def test_owner_can_edit_and_delete_own_pending_submission(self):
        owner = self.submission.pengguna
        owner.profile.role = Profile.Role.USER
        owner.profile.save()
        self.client.force_login(owner)

        edit_response = self.client.patch(
            self.detail_url,
            {
                "nama_barang": "Barang diperbarui",
                "catatan_tambahan": "Catatan baru",
            },
            content_type="application/json",
        )

        self.assertEqual(edit_response.status_code, 200)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.nama_barang, "Barang diperbarui")
        self.assertEqual(self.submission.catatan_tambahan, "Catatan baru")

        delete_response = self.client.delete(self.detail_url)

        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(
            Pemeriksaan.objects.filter(pk=self.submission.pk).exists()
        )

    def test_owner_cannot_edit_or_delete_processed_submission(self):
        owner = self.submission.pengguna
        owner.profile.role = Profile.Role.USER
        owner.profile.save()
        self.submission.kategori_penanganan = "Reuse"
        self.submission.save(update_fields=["kategori_penanganan"])
        self.client.force_login(owner)

        edit_response = self.client.patch(
            self.detail_url,
            {"nama_barang": "Tidak boleh berubah"},
            content_type="application/json",
        )
        delete_response = self.client.delete(self.detail_url)

        self.assertEqual(edit_response.status_code, 403)
        self.assertEqual(delete_response.status_code, 403)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.nama_barang, "Barang API")
        self.assertTrue(
            Pemeriksaan.objects.filter(pk=self.submission.pk).exists()
        )


class PenangananPermissionTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username="permission_manager")
        self.manager.profile.role = Profile.Role.MANAGER
        self.manager.profile.save()
        self.user = User.objects.create_user(username="permission_user")
        self.other_user = User.objects.create_user(username="permission_other")
        self.pending_submission = Pemeriksaan.objects.create(
            pengguna=self.user,
            nama_barang="Barang menunggu",
            kategori_barang="Elektronik",
            kondisi_barang="Layak pakai",
        )
        self.processed_submission = Pemeriksaan.objects.create(
            pengguna=self.user,
            nama_barang="Barang diproses",
            kategori_barang="Elektronik",
            kondisi_barang="Layak pakai",
            kategori_penanganan="Reuse",
        )
        self.can_delete = CanDeleteDepositRequest()
        self.can_submit = CanSubmitDepositRequest()
        self.can_view = CanViewInspectionResults()
        self.is_manager = IsManager()
        self.api_permission = CanAccessSubmissionApi()

    def request(self, method, user=None):
        request = getattr(RequestFactory(), method.lower())("/")
        request.user = user or AnonymousUser()
        return request

    def test_anonymous_user_is_read_only(self):
        get_request = self.request("GET")
        post_request = self.request("POST")

        self.assertTrue(self.can_view.has_permission(get_request, None))
        self.assertTrue(
            self.can_view.has_object_permission(
                get_request, None, self.pending_submission
            )
        )
        self.assertFalse(self.can_submit.has_permission(post_request, None))
        self.assertFalse(self.can_delete.has_permission(post_request, None))
        self.assertFalse(
            self.can_delete.has_permission(self.request("DELETE"), None)
        )

    def test_submission_api_role_and_method_matrix(self):
        for role in Profile.Role:
            account = User.objects.create_user(
                username=f"api_permission_{role.value}"
            )
            account.profile.role = role
            account.profile.save()

            with self.subTest(role=role, method="GET"):
                self.assertTrue(
                    self.api_permission.has_permission(
                        self.request("GET", account),
                        None,
                    )
                )

            for method in ("POST", "PUT", "PATCH", "DELETE"):
                with self.subTest(role=role, method=method):
                    self.assertEqual(
                        self.api_permission.has_permission(
                            self.request(method, account),
                            None,
                        ),
                        role in (Profile.Role.USER, Profile.Role.MANAGER),
                    )

    def test_submission_api_denies_anonymous_and_missing_profiles(self):
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(user="anonymous", method=method):
                self.assertFalse(
                    self.api_permission.has_permission(
                        self.request(method),
                        None,
                    )
                )

        account_without_profile = User.objects.create_user(
            username="permission_no_profile"
        )
        account_without_profile.profile.delete()

        self.assertFalse(
            user_has_role(
                account_without_profile,
                Profile.Role.USER,
                Profile.Role.MANAGER,
                Profile.Role.PARTNER,
            )
        )
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(user="missing_profile", method=method):
                self.assertFalse(
                    self.api_permission.has_permission(
                        self.request(method, account_without_profile),
                        None,
                    )
                )

    def test_user_can_submit_and_delete_only_owned_pending_requests(self):
        self.assertTrue(
            self.can_submit.has_permission(self.request("POST", self.user), None)
        )
        self.assertTrue(
            self.can_delete.has_permission(self.request("DELETE", self.user), None)
        )
        self.assertTrue(
            self.can_view.has_object_permission(
                self.request("GET", self.user),
                None,
                self.pending_submission,
            )
        )
        self.assertFalse(
            self.can_view.has_object_permission(
                self.request("GET", self.other_user),
                None,
                self.pending_submission,
            )
        )
        self.assertTrue(
            self.can_delete.has_object_permission(
                self.request("DELETE", self.user),
                None,
                self.pending_submission,
            )
        )
        self.assertFalse(
            self.can_delete.has_object_permission(
                self.request("DELETE", self.user),
                None,
                self.processed_submission,
            )
        )
        self.assertFalse(
            self.can_delete.has_object_permission(
                self.request("DELETE", self.other_user),
                None,
                self.pending_submission,
            )
        )

    def test_manager_can_inspect_and_delete_processed_requests(self):
        self.assertTrue(
            self.can_delete.has_permission(self.request("DELETE", self.manager), None)
        )
        self.assertTrue(
            self.is_manager.has_permission(self.request("PATCH", self.manager), None)
        )
        self.assertTrue(
            self.can_view.has_object_permission(
                self.request("GET", self.manager),
                None,
                self.pending_submission,
            )
        )
        self.assertTrue(
            self.is_manager.has_object_permission(
                self.request("PATCH", self.manager),
                None,
                self.pending_submission,
            )
        )
        self.assertTrue(
            self.can_delete.has_object_permission(
                self.request("DELETE", self.manager),
                None,
                self.processed_submission,
            )
        )
        self.assertFalse(
            self.can_submit.has_permission(self.request("POST", self.manager), None)
        )


class ManagerRolePermissionTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username="pengelola")
        self.manager.profile.role = Profile.Role.MANAGER
        self.manager.profile.save()
        self.user = User.objects.create_user(username="warga")

        self.user_submission = Pemeriksaan.objects.create(
            pengguna=self.user,
            nama_barang="Barang warga",
            kategori_barang="Elektronik",
            kondisi_barang="Layak pakai",
            kategori_penanganan="Recycle",
        )
        self.other_submission = Pemeriksaan.objects.create(
            pengguna=self.manager,
            nama_barang="Barang pengelola",
            kategori_barang="Elektronik",
            kondisi_barang="Layak pakai",
            kategori_penanganan="Recycle",
        )

    def test_manager_role_sees_all_submissions(self):
        self.client.force_login(self.manager)

        response = self.client.get(reverse("penanganan:daftar_pengajuan"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.user_submission.nama_barang)
        self.assertContains(response, self.other_submission.nama_barang)

    def test_user_role_sees_only_own_submissions(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("penanganan:daftar_pengajuan"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.user_submission.nama_barang)
        self.assertNotContains(response, self.other_submission.nama_barang)

    def test_only_manager_role_can_review_submissions(self):
        review_url = reverse(
            "penanganan:periksa_pengajuan",
            args=[self.user_submission.pk],
        )

        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(review_url).status_code, 200)

        self.client.force_login(self.user)
        self.assertEqual(self.client.get(review_url).status_code, 403)

    def test_manager_can_delete_processed_submission(self):
        delete_url = reverse(
            "penanganan:hapus_pengajuan",
            args=[self.user_submission.pk],
        )
        self.client.force_login(self.manager)

        response = self.client.post(delete_url)

        self.assertRedirects(
            response,
            reverse("penanganan:daftar_pengajuan"),
            fetch_redirect_response=False,
        )
        self.assertFalse(
            Pemeriksaan.objects.filter(pk=self.user_submission.pk).exists()
        )

    def test_user_can_delete_own_pending_submission(self):
        self.user_submission.kategori_penanganan = "Menunggu"
        self.user_submission.save(update_fields=["kategori_penanganan"])
        delete_url = reverse(
            "penanganan:hapus_pengajuan",
            args=[self.user_submission.pk],
        )
        self.client.force_login(self.user)

        response = self.client.post(delete_url)

        self.assertRedirects(
            response,
            reverse("penanganan:daftar_pengajuan"),
            fetch_redirect_response=False,
        )
        self.assertFalse(
            Pemeriksaan.objects.filter(pk=self.user_submission.pk).exists()
        )

    def test_regular_user_cannot_delete_processed_submission(self):
        delete_url = reverse(
            "penanganan:hapus_pengajuan",
            args=[self.user_submission.pk],
        )
        self.client.force_login(self.user)

        response = self.client.post(delete_url)

        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            Pemeriksaan.objects.filter(pk=self.user_submission.pk).exists()
        )

    def test_manager_cannot_submit_deposit_request(self):
        submit_url = reverse("penanganan:tambah_pengajuan")
        self.client.force_login(self.manager)

        self.assertEqual(self.client.get(submit_url).status_code, 403)
        self.assertEqual(self.client.post(submit_url).status_code, 403)

    def test_manager_sees_delete_button_for_processed_submission(self):
        self.client.force_login(self.manager)

        response = self.client.get(reverse("penanganan:daftar_pengajuan"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("penanganan:hapus_pengajuan", args=[self.user_submission.pk]),
        )

    def test_regular_user_does_not_see_delete_button_for_processed_submission(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("penanganan:daftar_pengajuan"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            reverse("penanganan:hapus_pengajuan", args=[self.user_submission.pk]),
        )

    def test_invalid_review_form_does_not_update_submission(self):
        self.client.force_login(self.manager)
        review_url = reverse(
            "penanganan:periksa_pengajuan",
            args=[self.user_submission.pk],
        )

        response = self.client.post(
            review_url,
            {"kategori_penanganan": "invalid", "mitra_rekomendasi": "", "rekomendasi_penanganan": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.user_submission.refresh_from_db()
        self.assertEqual(self.user_submission.kategori_penanganan, "Recycle")
        self.assertTrue(response.context["form"].errors)

    def test_valid_review_form_updates_submission(self):
        self.client.force_login(self.manager)
        review_url = reverse(
            "penanganan:periksa_pengajuan",
            args=[self.user_submission.pk],
        )

        response = self.client.post(
            review_url,
            {
                "kategori_penanganan": "Reuse",
                "mitra_rekomendasi": "Mitra lokal",
                "rekomendasi_penanganan": "Dapat digunakan kembali",
            },
        )

        self.assertRedirects(
            response,
            reverse("penanganan:daftar_pengajuan"),
            fetch_redirect_response=False,
        )
        self.user_submission.refresh_from_db()
        self.assertEqual(self.user_submission.kategori_penanganan, "Reuse")
        self.assertEqual(self.user_submission.mitra_rekomendasi, "Mitra lokal")
        self.assertEqual(
            self.user_submission.rekomendasi_penanganan,
            "Dapat digunakan kembali",
        )


class EditPengajuanFormTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="pengaju_edit")
        self.pemeriksaan = Pemeriksaan.objects.create(
            pengguna=self.user,
            nama_barang="Barang awal",
            kategori_barang="Elektronik",
            kondisi_barang="Layak pakai",
        )
        self.client.force_login(self.user)
        self.url = reverse("penanganan:edit_pengajuan", args=[self.pemeriksaan.pk])

    def test_edit_form_updates_submission_without_requiring_new_photos(self):
        response = self.client.post(
            self.url,
            {
                "nama_barang": "Barang diperbarui",
                "kategori_barang": "Pakaian",
                "kondisi_barang": "Sangat baik",
                "catatan_tambahan": "Catatan baru",
            },
        )

        self.assertRedirects(
            response,
            reverse("penanganan:daftar_pengajuan"),
            fetch_redirect_response=False,
        )
        self.pemeriksaan.refresh_from_db()
        self.assertEqual(self.pemeriksaan.nama_barang, "Barang diperbarui")
        self.assertEqual(self.pemeriksaan.kategori_barang, "Pakaian")
        self.assertEqual(self.pemeriksaan.catatan_tambahan, "Catatan baru")

    def test_invalid_edit_form_does_not_update_submission(self):
        response = self.client.post(
            self.url,
            {
                "nama_barang": "Barang diperbarui",
                "kategori_barang": "Pakaian",
                "kondisi_barang": "invalid",
                "catatan_tambahan": "Catatan baru",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.pemeriksaan.refresh_from_db()
        self.assertEqual(self.pemeriksaan.nama_barang, "Barang awal")
        self.assertIn("kondisi_barang", response.context["form"].errors)


class DaftarPengajuanNavigationTests(TestCase):
    def test_anonymous_user_is_redirected_to_login_when_viewing_submissions(self):
        list_url = reverse("penanganan:daftar_pengajuan")

        response = self.client.get(list_url)

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={list_url}",
            fetch_redirect_response=False,
        )

    def test_anonymous_user_is_redirected_to_login_when_submitting_item(self):
        submit_url = reverse("penanganan:tambah_pengajuan")

        response = self.client.get(submit_url)

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={submit_url}",
            fetch_redirect_response=False,
        )

    def test_authenticated_user_sees_penanganan_as_current_navigation(self):
        user = User.objects.create_user(username="warga")
        self.client.force_login(user)

        response = self.client.get(reverse("penanganan:daftar_pengajuan"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["active_nav"], "penanganan")
        self.assertContains(response, reverse("penanganan:daftar_pengajuan"))
        self.assertContains(response, reverse("penanganan:tambah_pengajuan"))
        self.assertEqual(response.content.count(b'aria-current="page"'), 2)


class FotoBarangUploadTests(TestCase):
    def test_submission_accepts_one_image(self):
        user = User.objects.create_user(username="pengaju_satu_foto")
        self.client.force_login(user)
        image_data = BytesIO()
        Image.new("RGB", (4, 4), color="green").save(image_data, format="PNG")

        response = self.client.post(
            reverse("penanganan:tambah_pengajuan"),
            {
                "nama_barang": "Barang uji",
                "kategori_barang": "Lainnya",
                "kondisi_barang": "Layak pakai",
                "catatan_tambahan": "",
                "foto_barang": SimpleUploadedFile(
                    "depan.png",
                    image_data.getvalue(),
                    content_type="image/png",
                ),
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("penanganan:daftar_pengajuan"))
        self.assertEqual(Pemeriksaan.objects.count(), 1)
        foto = FotoBarang.objects.get()
        self.assertTrue(foto.gambar.name.startswith("static/img/"))
        self.assertTrue(foto.gambar.storage.exists(foto.gambar.name))
        foto.gambar.delete()

    def test_submission_upload_field_uses_single_file_input(self):
        field = PengajuanForm().fields["foto_barang"]

        self.assertFalse(field.widget.allow_multiple_selected)

    def test_edit_form_does_not_require_a_new_image(self):
        self.assertFalse(EditPengajuanForm().fields["foto_barang"].required)


class PenangananPhotoAccessTests(TestCase):
    def setUp(self):
        self.media_dir = TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_dir.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        self.owner = User.objects.create_user(username="photo_owner")
        submission = Pemeriksaan.objects.create(
            pengguna=self.owner,
            nama_barang="Barang foto",
            kategori_barang="Elektronik",
            kondisi_barang="Layak pakai",
        )
        image_data = BytesIO()
        Image.new("RGB", (4, 4), color="blue").save(image_data, format="PNG")
        self.photo = FotoBarang.objects.create(
            pemeriksaan=submission,
            gambar=SimpleUploadedFile(
                "barang.png",
                image_data.getvalue(),
                content_type="image/png",
            ),
        )

    def test_only_owner_and_manager_can_access_photo(self):
        photo_url = self.photo.gambar.url

        self.assertEqual(self.client.get(photo_url).status_code, 404)

        other_user = User.objects.create_user(username="photo_other")
        self.client.force_login(other_user)
        self.assertEqual(self.client.get(photo_url).status_code, 404)

        self.client.force_login(self.owner)
        owner_response = self.client.get(photo_url)
        self.assertEqual(owner_response.status_code, 200)
        self.assertEqual(owner_response["Cache-Control"], "private, no-store")
        owner_response.close()

        manager = User.objects.create_user(username="photo_manager")
        manager.profile.role = Profile.Role.MANAGER
        manager.profile.save()
        self.client.force_login(manager)
        manager_response = self.client.get(photo_url)
        self.assertEqual(manager_response.status_code, 200)
        self.assertEqual(manager_response["Cache-Control"], "private, no-store")
        manager_response.close()

    def test_user_without_profile_cannot_access_photo(self):
        account = User.objects.create_user(username="photo_no_profile")
        self.client.force_login(account)
        account.profile.delete()

        self.assertEqual(
            self.client.get(self.photo.gambar.url).status_code,
            404,
        )
