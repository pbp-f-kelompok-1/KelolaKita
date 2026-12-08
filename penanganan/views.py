from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.views.static import serve
from penanganan.forms import EditPengajuanForm, HasilPemeriksaanForm, PengajuanForm
from penanganan.models import Pemeriksaan, FotoBarang
from penanganan.permissions import (
    CanDeleteDepositRequest,
    CanSubmitDepositRequest,
    CanViewInspectionResults,
    IsManager,
    user_has_role,
)
from accounts.models import Profile


def _enforce_permission(permission_class, request, obj=None):
    permission = permission_class()
    if not permission.has_permission(request, None):
        raise PermissionDenied
    if obj is not None and not permission.has_object_permission(request, None, obj):
        raise PermissionDenied


def serve_penanganan_photo(request, path, storage_prefix):
    photo_path = f"{storage_prefix}{path}"
    photo = (
        FotoBarang.objects.select_related("pemeriksaan")
        .filter(gambar=photo_path)
        .first()
    )
    if photo is None:
        raise Http404

    user = request.user
    if not user.is_authenticated:
        raise Http404
    is_manager = user_has_role(user, Profile.Role.MANAGER)
    is_allowed_role = user_has_role(
        user,
        Profile.Role.USER,
        Profile.Role.MANAGER,
        Profile.Role.PARTNER,
    )
    if not is_allowed_role or (
        not is_manager and photo.pemeriksaan.pengguna_id != user.pk
    ):
        raise Http404

    response = serve(request, photo_path, document_root=settings.MEDIA_ROOT)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# Membuat data pemeriksaan
@login_required
def tambah_pengajuan(request):
    _enforce_permission(CanSubmitDepositRequest, request)
    form = (
        PengajuanForm(request.POST, request.FILES)
        if request.method == "POST"
        else PengajuanForm()
    )
    if request.method == "POST" and form.is_valid():
        pemeriksaan = form.save(commit=False)
        pemeriksaan.pengguna = request.user
        pemeriksaan.save()

        foto = form.cleaned_data["foto_barang"]
        if foto:
            FotoBarang.objects.create(
                pemeriksaan=pemeriksaan,
                gambar=foto,
            )

        messages.success(request, "Pengajuan barang berhasil ditambahkan!")
        return redirect("penanganan:daftar_pengajuan")

    return render(request, "penanganan/pengajuan_form.html", {
        "form": form,
        "active_nav": "penanganan",
    })

# Melihat hasil pemeriksaan dan kategori penanganan
@login_required
def daftar_pengajuan(request):
    _enforce_permission(CanViewInspectionResults, request)
    pengelola = IsManager().has_permission(request, None)
    can_submit = CanSubmitDepositRequest().has_permission(request, None)
    if not request.user.is_authenticated or pengelola:
        daftar_pemeriksaan = Pemeriksaan.objects.all().order_by('-created_at')
    else:
        daftar_pemeriksaan = Pemeriksaan.objects.filter(pengguna=request.user).order_by('-created_at')

    context = {
        "daftar_pemeriksaan": daftar_pemeriksaan,
        "is_pengelola": pengelola,
        "can_submit": can_submit,
        "active_nav": "penanganan",
    }
    return render(request, "penanganan/daftar_pengajuan.html", context)


# Mengubah hasil pemeriksaan apabila diperlukan
@login_required
def periksa_pengajuan(request, pk):
    _enforce_permission(IsManager, request)
        
    # Ambil objek pemeriksaan berdasarkan ID-nya
    pemeriksaan = get_object_or_404(Pemeriksaan, pk=pk) 
    
    form = (
        HasilPemeriksaanForm(request.POST, instance=pemeriksaan)
        if request.method == "POST"
        else HasilPemeriksaanForm(instance=pemeriksaan)
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Hasil pemeriksaan berhasil disimpan!")
        return redirect("penanganan:daftar_pengajuan")
        
    context = {
        "pemeriksaan": pemeriksaan,
        "form": form,
        "active_nav": "penanganan",
    }
    return render(request, "penanganan/update_pemeriksaan.html", context)

# Menghapus data pemeriksaan sesuai kewenangan
@login_required
def hapus_pengajuan(request, pk):
    # Ambil objek pemeriksaan berdasarkan ID-nya
    pemeriksaan = get_object_or_404(Pemeriksaan, pk=pk)
    _enforce_permission(CanDeleteDepositRequest, request, pemeriksaan)
    
    # Proses Hapus
    if request.method in ("POST", "DELETE"):
        pemeriksaan.delete()
        messages.success(request, "Data pengajuan berhasil dihapus!")
        return redirect("penanganan:daftar_pengajuan")
        
    return redirect("penanganan:daftar_pengajuan")

@login_required
def edit_pengajuan(request, pk):
    _enforce_permission(CanSubmitDepositRequest, request)
    pemeriksaan = get_object_or_404(Pemeriksaan, pk=pk)

    # Validasi Autentikasi & Kewenangan
    if pemeriksaan.pengguna != request.user:
        raise PermissionDenied
    
    if pemeriksaan.kategori_penanganan != 'Menunggu':
        messages.error(request, "Data yang sudah diproses tidak dapat diubah lagi.")
        return redirect("penanganan:daftar_pengajuan")

    form = (
        EditPengajuanForm(request.POST, request.FILES, instance=pemeriksaan)
        if request.method == "POST"
        else EditPengajuanForm(instance=pemeriksaan)
    )
    if request.method == "POST" and form.is_valid():
        pemeriksaan = form.save()
        foto_nueva = form.cleaned_data["foto_barang"]

        if foto_nueva:
            pemeriksaan.foto_barang.all().delete()
            FotoBarang.objects.create(pemeriksaan=pemeriksaan, gambar=foto_nueva)

        messages.success(request, "Pengajuan barang berhasil diperbarui!")
        return redirect("penanganan:daftar_pengajuan")

    # Tampilkan Form Edit (GET)
    context = {
        "pemeriksaan": pemeriksaan,
        "form": form,
        "active_nav": "penanganan",
    }
    return render(request, "penanganan/edit_pengajuan_form.html", context)