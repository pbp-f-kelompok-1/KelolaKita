"""Serializer DRF untuk API jadwal (modul Penyetoran & Penjemputan).

`PenjadwalanWriteSerializer` adalah padanan JSON dari `PenjadwalanForm`
(`Schedule/ScheduleForm.py`), dengan aturan yang sama:

- `approved_items`, `valid_dates`, dan `active_locations` disuntikkan dari
  view karena bergantung pada pengguna dan tanggal hari ini.
- Nomor HP dinormalisasi (spasi/strip dibuang) sebelum divalidasi regex.
- Field yang tidak relevan dengan `metode` dikosongkan, lalu aturan silang
  `Penjadwalan.clean()` (kurir wajib alamat, titik wajib lokasi mitra)
  ditegakkan ulang karena serializer tidak memanggil `full_clean()`.

Sisa kuota sesi dan sesi yang sudah lewat tetap dicek di view tepat sebelum
menyimpan, sama seperti `show_schedule`.
"""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db.models import Prefetch
from rest_framework import serializers

from Location.models import Location
from penanganan.models import FotoBarang, Pemeriksaan
from Schedule.models import Penjadwalan, phone_validator
from Schedule.views import PICKUP_SESSIONS, _booking_status


COORDINATE_STEP = Decimal("0.000001")
SESSION_TIMES = {session["value"]: session["time"] for session in PICKUP_SESSIONS}


class CoordinateField(serializers.DecimalField):
    """Koordinat (6 desimal) yang membulatkan masukan GPS presisi tinggi.

    `DecimalField` bawaan DRF menolak angka dengan lebih dari
    `decimal_places` digit, padahal GPS perangkat biasanya mengirim lebih.
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        super().__init__(max_digits=9, decimal_places=6, coerce_to_string=False, **kwargs)

    def to_internal_value(self, data):
        if data in ("", None):
            return None
        if isinstance(data, bool):
            self.fail("invalid")
        try:
            data = Decimal(str(data)).quantize(COORDINATE_STEP, rounding=ROUND_HALF_UP)
        except (InvalidOperation, ValueError, TypeError):
            self.fail("invalid")
        return super().to_internal_value(data)


# Foto barang diurutkan agar "foto pertama" selalu yang pertama diunggah. Pakai
# `FOTO_BARANG_PREFETCH` pada queryset Pemeriksaan, atau `BARANG_FOTO_PREFETCH`
# pada queryset Penjadwalan, agar daftar barang tidak memicu query per barang.
_FOTO_BARANG_ORDER = FotoBarang.objects.order_by("diunggah_pada", "pk")
FOTO_BARANG_PREFETCH = Prefetch("foto_barang", queryset=_FOTO_BARANG_ORDER)
BARANG_FOTO_PREFETCH = Prefetch("barang__foto_barang", queryset=_FOTO_BARANG_ORDER)


class BarangRingkasSerializer(serializers.ModelSerializer):
    foto_url = serializers.SerializerMethodField()

    class Meta:
        model = Pemeriksaan
        fields = (
            "id",
            "nama_barang",
            "kategori_barang",
            "kondisi_barang",
            "kategori_penanganan",
            "foto_url",
        )
        read_only_fields = fields

    def get_foto_url(self, item):
        """URL foto pertama barang, atau `None` bila belum ada foto.

        Berupa URL absolut bila `context["request"]` tersedia (sama seperti
        `cover_url` pada API edukasi), selain itu path `/media/...`.
        """
        foto = next(iter(item.foto_barang.all()), None)
        if foto is None or not foto.gambar:
            return None
        url = foto.gambar.url
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class LokasiMitraSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6, coerce_to_string=False, read_only=True)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6, coerce_to_string=False, read_only=True)

    class Meta:
        model = Location
        fields = (
            "id",
            "name",
            "address",
            "city",
            "province",
            "category",
            "category_label",
            "open_hours",
            "contact_person",
            "latitude",
            "longitude",
        )
        read_only_fields = fields


class PenjadwalanSerializer(serializers.ModelSerializer):
    """Representasi baca satu jadwal. Butuh `context["now"]` untuk status."""

    barang = BarangRingkasSerializer(many=True, read_only=True)
    lokasi_mitra = LokasiMitraSerializer(read_only=True, allow_null=True)
    metode_label = serializers.CharField(source="get_metode_display", read_only=True)
    sesi_label = serializers.CharField(source="get_sesi_display", read_only=True)
    sesi_waktu = serializers.SerializerMethodField()
    alamat_latitude = serializers.DecimalField(
        max_digits=9, decimal_places=6, coerce_to_string=False, read_only=True, allow_null=True,
    )
    alamat_longitude = serializers.DecimalField(
        max_digits=9, decimal_places=6, coerce_to_string=False, read_only=True, allow_null=True,
    )
    status = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()

    class Meta:
        model = Penjadwalan
        fields = (
            "id",
            "barang",
            "metode",
            "metode_label",
            "tanggal",
            "sesi",
            "sesi_label",
            "sesi_waktu",
            "nama_penerima",
            "nomor_hp",
            "alamat_penjemputan",
            "alamat_latitude",
            "alamat_longitude",
            "lokasi_mitra",
            "notes",
            "status",
            "can_edit",
            "can_cancel",
            "created_at",
        )
        read_only_fields = fields

    def get_sesi_waktu(self, booking):
        return SESSION_TIMES.get(booking.sesi, "")

    def get_status(self, booking):
        return _booking_status(booking, self.context.get("now"))

    def get_can_edit(self, booking):
        return self.get_status(booking) == "terjadwal"

    def get_can_cancel(self, booking):
        return self.get_status(booking) == "terjadwal"


class PenjadwalanWriteSerializer(serializers.ModelSerializer):
    """Validasi pembuatan/perubahan jadwal; padanan `PenjadwalanForm`."""

    barang = serializers.ManyRelatedField(
        child_relation=serializers.PrimaryKeyRelatedField(
            queryset=Pemeriksaan.objects.none(),
            pk_field=serializers.UUIDField(),
            error_messages={
                "does_not_exist": "Barang tidak tersedia untuk dijadwalkan.",
                "incorrect_type": "ID barang tidak valid.",
            },
        ),
        allow_empty=False,
        error_messages={
            "required": "Pilih minimal satu barang untuk dijadwalkan.",
            "empty": "Pilih minimal satu barang untuk dijadwalkan.",
            "not_a_list": "Barang harus berupa daftar ID.",
        },
    )
    lokasi_mitra = serializers.PrimaryKeyRelatedField(
        queryset=Location.objects.none(),
        pk_field=serializers.UUIDField(),
        required=False,
        allow_null=True,
        error_messages={
            "does_not_exist": "Lokasi mitra tidak tersedia.",
            "incorrect_type": "ID lokasi mitra tidak valid.",
        },
    )
    nama_penerima = serializers.CharField(max_length=150)
    nomor_hp = serializers.CharField(max_length=20)
    alamat_penjemputan = serializers.CharField(max_length=255, required=False, allow_blank=True)
    alamat_latitude = CoordinateField(min_value=Decimal("-90"), max_value=Decimal("90"))
    alamat_longitude = CoordinateField(min_value=Decimal("-180"), max_value=Decimal("180"))
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True)

    class Meta:
        model = Penjadwalan
        fields = (
            "barang",
            "metode",
            "tanggal",
            "sesi",
            "nama_penerima",
            "nomor_hp",
            "alamat_penjemputan",
            "alamat_latitude",
            "alamat_longitude",
            "lokasi_mitra",
            "notes",
        )

    def __init__(self, *args, approved_items=None, valid_dates=None, active_locations=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["barang"].child_relation.queryset = (
            approved_items if approved_items is not None else Pemeriksaan.objects.none()
        )
        self.fields["lokasi_mitra"].queryset = (
            active_locations if active_locations is not None else Location.objects.none()
        )
        self._valid_dates = set(valid_dates) if valid_dates is not None else None

    def validate_tanggal(self, tanggal):
        if self._valid_dates is not None and tanggal.isoformat() not in self._valid_dates:
            raise serializers.ValidationError("Tanggal di luar rentang yang tersedia.")
        return tanggal

    def validate_nomor_hp(self, value):
        normalized = re.sub(r"[\s-]", "", value.strip())
        try:
            phone_validator(normalized)
        except Exception as exc:  # django.core.exceptions.ValidationError
            raise serializers.ValidationError(phone_validator.message) from exc
        return normalized

    def _current(self, attrs, name, default=None):
        if name in attrs:
            return attrs[name]
        if self.instance is not None:
            return getattr(self.instance, name)
        return default

    def validate(self, attrs):
        metode = self._current(attrs, "metode")
        if metode == Penjadwalan.Metode.titik:
            attrs["alamat_penjemputan"] = ""
            attrs["alamat_latitude"] = None
            attrs["alamat_longitude"] = None
            if self._current(attrs, "lokasi_mitra") is None:
                raise serializers.ValidationError(
                    {"lokasi_mitra": ["Lokasi mitra wajib dipilih untuk metode Antar sendiri."]}
                )
        elif metode == Penjadwalan.Metode.kurir:
            attrs["lokasi_mitra"] = None
            if not (self._current(attrs, "alamat_penjemputan", "") or "").strip():
                raise serializers.ValidationError(
                    {"alamat_penjemputan": ["Alamat penjemputan wajib diisi untuk metode Dijemput kurir."]}
                )
        return attrs
