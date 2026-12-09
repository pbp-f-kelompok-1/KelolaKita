# Kontrak API Jadwal (Penyetoran & Penjemputan)

API REST (Django REST Framework) untuk KelolaKita mobile, di bawah
`/api/v1/jadwal/` pada origin Django yang sama dengan API akun. Aturan
bisnisnya sama dengan halaman web `/jadwal/` karena memakai helper yang sama
di `Schedule/views.py`.

## Transport

- **Autentikasi** memakai sesi Django (`sessionid`). Login lewat
  `/api/v1/accounts/login/`, lihat [kontrak akun](../accounts/api-contract.md).
- **Request yang mengubah data** (`POST`, `PUT`, `PATCH`, `DELETE`) wajib
  membawa cookie `csrftoken` dan header `X-CSRFToken`. Token diambil dari
  `GET /api/v1/accounts/csrf/`.
- **Body request** berupa JSON (`Content-Type: application/json`).
  Respons berupa JSON, kecuali `204` yang body-nya kosong.
- **Semua respons** membawa header `Cache-Control: no-store`.
- **Format error** sama dengan API akun:
  - `{"code": "validation_error", "errors": {"field": ["pesan"]}}` (400)
  - `{"code": "<kode>", "detail": "<pesan>"}` untuk error lainnya

| Kode | Status | Arti |
|---|---|---|
| `validation_error` | 400 | Isian tidak valid; pesan per field (berbahasa Indonesia). |
| `malformed_request` | 400 | Body JSON rusak. |
| `authentication_required` | 403 | Tidak ada sesi login yang sah. |
| `csrf_failed` | 403 | Token CSRF hilang/kedaluwarsa; ambil ulang lalu ulangi dengan sengaja. |
| `not_found` | 404 | Jadwal tidak ada atau bukan milik pengguna. |
| `method_not_allowed` | 405 | Metode HTTP tidak didukung. |
| `session_full` | 409 | Kuota sesi (5 per sesi per tanggal) sudah habis. |
| `change_window_closed` | 409 | Sudah lewat batas ubah/batal (12 jam sebelum sesi). |

## Endpoint

| Metode & URL | Fungsi | Sukses |
|---|---|---|
| `GET /api/v1/jadwal/opsi/` | Data untuk form buat jadwal | 200 `Opsi` |
| `GET /api/v1/jadwal/opsi/?jadwal=<id>` | Data untuk form ubah jadwal `<id>` | 200 `Opsi` |
| `GET /api/v1/jadwal/[?status=terjadwal\|selesai]` | Riwayat jadwal milik pengguna | 200 `{"jadwal": [Jadwal], "filter_status": ""}` |
| `POST /api/v1/jadwal/` | Membuat jadwal | 201 `{"jadwal": Jadwal}` |
| `GET /api/v1/jadwal/<id>/` | Detail jadwal | 200 `{"jadwal": Jadwal}` |
| `PUT /api/v1/jadwal/<id>/` | Mengganti seluruh isian jadwal | 200 `{"jadwal": Jadwal}` |
| `PATCH /api/v1/jadwal/<id>/` | Mengubah sebagian isian jadwal | 200 `{"jadwal": Jadwal}` |
| `DELETE /api/v1/jadwal/<id>/` | Membatalkan jadwal | 204 |

Filter `status=terjadwal` juga mencakup status `terkunci`. Nilai `status`
selain `terjadwal` dan `selesai` diabaikan.

### Body `POST` / `PUT` / `PATCH`

```json
{
  "barang": ["<uuid Pemeriksaan>", "..."],
  "metode": "kurir",
  "tanggal": "2026-12-10",
  "sesi": "pagi",
  "nama_penerima": "Budi Santoso",
  "nomor_hp": "0812-3456-789",
  "alamat_penjemputan": "Jl. Melati No. 5",
  "alamat_latitude": -6.361234,
  "alamat_longitude": 106.827654,
  "lokasi_mitra": null,
  "notes": "Pagar hijau"
}
```

- **`barang`**: minimal satu ID. Barang harus milik pengguna, sudah
  diperiksa (bukan `Menunggu`), dan belum ada di jadwal lain. Pada mode ubah,
  barang di jadwal itu sendiri tetap boleh dipilih. Ambil daftar yang sah
  dari `opsi.barang`.
- **`metode`**:
  - `kurir`: `alamat_penjemputan` wajib diisi; `lokasi_mitra` dikosongkan
    otomatis.
  - `titik`: `lokasi_mitra` wajib berupa UUID lokasi aktif;
    `alamat_penjemputan` dan koordinat dikosongkan otomatis.
- **`tanggal`**: harus salah satu dari `opsi.tanggal` (30 hari ke depan,
  termasuk hari ini).
- **`sesi`**: `pagi` (08.00–11.30) atau `siang` (13.00–16.30). Sesi hari ini
  yang sudah berakhir ditolak dengan `validation_error` pada field `sesi`.
- **`nomor_hp`**: spasi dan strip dibuang, lalu nomor harus cocok dengan
  `08…` atau `+628…`.
- **Koordinat**: opsional dan boleh `null`; dibulatkan ke 6 desimal.
- **`notes`**: opsional.
- **`PATCH`**: field yang tidak dikirim tetap memakai nilai lama.

### Bentuk `BarangRingkas`

Dipakai di `opsi.barang` dan `Jadwal.barang`, berasal dari `Pemeriksaan`.

- **`foto_url`**: URL absolut foto pertama barang (`FotoBarang` yang paling
  awal diunggah), atau `null` bila barang belum punya foto. Klien harus
  menampilkan pengganti saat `null` atau saat gambar gagal dimuat.

### Bentuk `Jadwal`

```json
{
  "id": 12,
  "barang": [{"id": "uuid", "nama_barang": "Botol plastik", "kategori_barang": "Plastik",
              "kondisi_barang": "Layak pakai", "kategori_penanganan": "Recycle",
              "foto_url": "https://host/media/static/img/botol.jpg"}],
  "metode": "kurir", "metode_label": "Dijemput kurir",
  "tanggal": "2026-12-10", "sesi": "pagi", "sesi_label": "Pagi", "sesi_waktu": "08.00–11.30",
  "nama_penerima": "Budi Santoso", "nomor_hp": "08123456789",
  "alamat_penjemputan": "Jl. Melati No. 5", "alamat_latitude": -6.361234, "alamat_longitude": 106.827654,
  "lokasi_mitra": null,
  "notes": "Pagar hijau",
  "status": "terjadwal", "can_edit": true, "can_cancel": true,
  "created_at": "2026-12-07T11:30:00+07:00"
}
```

- **`status`**:
  - `terjadwal`: masih bisa diubah atau dibatalkan.
  - `terkunci`: kurang dari 12 jam sebelum sesi dimulai.
  - `selesai`: sesi sudah berakhir.
- **`lokasi_mitra`**: berisi `null` atau `LokasiMitra`:
  `{id, name, address, city, province, category, category_label, open_hours,
  contact_person, latitude, longitude}`.
- **Koordinat** dikirim sebagai angka (bukan string) atau `null`.

### Bentuk `Opsi`

```json
{
  "metode": [{"value": "kurir", "label": "Dijemput kurir", "deskripsi": "Dari alamat utama",
              "info_judul": "Estimasi kedatangan", "info_isi": "..."}],
  "sesi": [{"value": "pagi", "label": "Pagi", "waktu": "08.00–11.30"}],
  "tanggal": [{"iso": "2026-12-07", "label": "Senin, 7 Desember 2026",
               "sesi": {"pagi": {"sisa": 5, "lewat": false}, "siang": {"sisa": 3, "lewat": false}}}],
  "barang": [BarangRingkas],
  "lokasi_mitra": [LokasiMitra],
  "kuota_per_sesi": {"pagi": 5, "siang": 5},
  "batas_ubah_jam": 12,
  "jadwal": null
}
```

Pada mode ubah (`?jadwal=<id>`):

- `jadwal` berisi `Jadwal` yang sedang diubah.
- Tanggal jadwal itu tetap ada di daftar `tanggal` meski sudah di luar jendela.
- Slot milik jadwal itu tidak dihitung terpakai.

Bila jadwal sudah terkunci, respons yang dikembalikan adalah
`change_window_closed`.

## Catatan untuk klien

- **Sisa kuota hanya informasi.** Kuota dicek ulang tepat sebelum
  menyimpan. Bila mendapat `session_full`, muat ulang `opsi` lalu minta
  pengguna memilih sesi lain.
- **Jangan otomatis mengulang request yang timeout.** Untuk `POST`, `PUT`,
  `PATCH`, atau `DELETE` yang timeout, muat ulang riwayat dulu untuk
  memastikan hasilnya sebelum mencoba lagi.
- **`404` berarti jadwal sudah tidak ada** (misalnya sudah dibatalkan dari
  web) atau bukan milik akun ini.
- **Uji lokal:**
  `env/bin/python manage.py test Schedule.tests_api --noinput`
