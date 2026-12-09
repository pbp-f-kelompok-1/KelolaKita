"""API REST (DRF) modul Penyetoran & Penjemputan untuk KelolaKita mobile.

Semua endpoint memakai sesi Django + CSRF dan format error yang sama dengan
API akun (`accounts.api.base.AccountAPIView`), sehingga klien Flutter dapat
memakai satu transport bersama:

- `{"code": "validation_error", "errors": {"field": ["pesan"]}}` (400)
- `{"code": "authentication_required" | "csrf_failed" | ..., "detail": "..."}`

Aturan bisnis (kuota sesi, sesi lewat, batas ubah/batal 12 jam, barang
milik sendiri) memakai helper yang sama dengan halaman web di
`Schedule/views.py`.
"""

import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework import exceptions, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.api.base import AccountAPIView
from Schedule.models import Penjadwalan
from Schedule.serializers import (
    BARANG_FOTO_PREFETCH,
    FOTO_BARANG_PREFETCH,
    BarangRingkasSerializer,
    LokasiMitraSerializer,
    PenjadwalanSerializer,
    PenjadwalanWriteSerializer,
)
from Schedule.views import (
    CANCEL_CUTOFF_HOURS,
    DAY_FULL_ID,
    MONTH_FULL_ID,
    PICKUP_METHODS,
    PICKUP_SESSIONS,
    SESSION_QUOTAS,
    STATUS_FILTER_GROUPS,
    _active_locations,
    _approved_items,
    _availability_for_dates,
    _booking_status,
    _change_cutoff,
    _editable_items,
    _is_session_passed,
    _owned_bookings,
    _passed_sessions_for_dates,
    _upcoming_dates,
)


class SessionFull(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Sesi yang dipilih sudah penuh, silakan pilih sesi lain."
    default_code = "session_full"


class ChangeWindowClosed(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = f"Jadwal ini sudah melewati batas waktu perubahan ({CANCEL_CUTOFF_HOURS} jam sebelum sesi)."
    default_code = "change_window_closed"


class ScheduleAPIView(AccountAPIView):
    """Basis API jadwal: sesi + CSRF, JSON saja, wajib login."""

    permission_classes = [IsAuthenticated]

    def get_booking(self, request, pk):
        booking = (
            _owned_bookings(request.user)
            .prefetch_related("barang", BARANG_FOTO_PREFETCH)
            .select_related("lokasi_mitra")
            .filter(pk=pk)
            .first()
        )
        if booking is None:
            # Raise NotFound (bukan Http404) agar envelope `code` tetap terisi.
            raise exceptions.NotFound("Jadwal tidak ditemukan.")
        return booking

    @staticmethod
    def ensure_changeable(booking, detail=None):
        if timezone.now() > _change_cutoff(booking):
            raise ChangeWindowClosed(detail)

    @staticmethod
    def ensure_slot_available(tanggal, sesi, exclude_pk=None):
        if _is_session_passed(tanggal, sesi):
            raise serializers.ValidationError(
                {"sesi": ["Sesi yang dipilih sudah lewat untuk hari ini, silakan pilih sesi atau tanggal lain."]}
            )
        booked = Penjadwalan.objects.filter(tanggal=tanggal, sesi=sesi)
        if exclude_pk is not None:
            booked = booked.exclude(pk=exclude_pk)
        if SESSION_QUOTAS[sesi] - booked.count() <= 0:
            raise SessionFull()

    def represent(self, booking):
        return PenjadwalanSerializer(
            booking, context={"now": timezone.now(), "request": self.request}
        ).data


def _dates_with_booking(dates, booking):
    """Sertakan tanggal jadwal yang sedang diubah bila sudah di luar jendela."""
    iso = booking.tanggal.isoformat()
    if iso in {d["iso"] for d in dates}:
        return dates
    return [{
        "iso": iso,
        "full_label": (
            f"{DAY_FULL_ID[booking.tanggal.weekday()]}, {booking.tanggal.day} "
            f"{MONTH_FULL_ID[booking.tanggal.month - 1]} {booking.tanggal.year}"
        ),
    }] + dates


class JadwalOptionsView(ScheduleAPIView):
    """`GET /api/v1/jadwal/opsi/[?jadwal=<id>]`: data untuk mengisi form jadwal.

    Tanpa `jadwal`, barang yang ditawarkan adalah barang yang sudah diperiksa
    dan belum dijadwalkan. Dengan `jadwal=<id>` (mode ubah), barang di jadwal
    itu ikut ditawarkan dan slot miliknya sendiri tidak dihitung penuh.
    """

    def get(self, request):
        booking = None
        raw_id = request.query_params.get("jadwal")
        if raw_id not in (None, ""):
            try:
                booking_id = int(raw_id)
            except ValueError:
                raise serializers.ValidationError({"jadwal": ["ID jadwal tidak valid."]})
            booking = self.get_booking(request, booking_id)
            self.ensure_changeable(booking)

        dates = _upcoming_dates()
        if booking is not None:
            dates = _dates_with_booking(dates, booking)
            items = _editable_items(request.user, booking)
        else:
            items = _approved_items(request.user)

        availability = _availability_for_dates(dates)
        passed = _passed_sessions_for_dates(dates)
        if booking is not None:
            own_slot = availability[booking.tanggal.isoformat()]
            own_slot[booking.sesi] = min(own_slot[booking.sesi] + 1, SESSION_QUOTAS[booking.sesi])

        return Response({
            "metode": [
                {
                    "value": method["value"],
                    "label": method["title"],
                    "deskripsi": method["description"],
                    "info_judul": method["info_title"],
                    "info_isi": method["info_body"],
                }
                for method in PICKUP_METHODS
            ],
            "sesi": [
                {"value": session["value"], "label": session["name"], "waktu": session["time"]}
                for session in PICKUP_SESSIONS
            ],
            "tanggal": [
                {
                    "iso": d["iso"],
                    "label": d["full_label"],
                    "sesi": {
                        sesi: {"sisa": availability[d["iso"]][sesi], "lewat": passed[d["iso"]][sesi]}
                        for sesi in SESSION_QUOTAS
                    },
                }
                for d in dates
            ],
            "barang": BarangRingkasSerializer(
                items.prefetch_related(FOTO_BARANG_PREFETCH),
                many=True,
                context={"request": request},
            ).data,
            "lokasi_mitra": LokasiMitraSerializer(_active_locations(), many=True).data,
            "kuota_per_sesi": SESSION_QUOTAS,
            "batas_ubah_jam": CANCEL_CUTOFF_HOURS,
            "jadwal": self.represent(booking) if booking is not None else None,
        })


class JadwalListView(ScheduleAPIView):
    """`GET /api/v1/jadwal/[?status=terjadwal|selesai]` dan `POST /api/v1/jadwal/`."""

    def get(self, request):
        now = timezone.now()
        bookings = (
            _owned_bookings(request.user)
            .prefetch_related("barang", BARANG_FOTO_PREFETCH)
            .select_related("lokasi_mitra")
            .order_by("tanggal", "sesi", "-created_at")
        )
        filter_status = request.query_params.get("status", "")
        if filter_status not in STATUS_FILTER_GROUPS:
            filter_status = ""
        if filter_status:
            group = STATUS_FILTER_GROUPS[filter_status]
            bookings = [b for b in bookings if _booking_status(b, now) in group]
        data = PenjadwalanSerializer(
            bookings, many=True, context={"now": now, "request": request}
        ).data
        return Response({"jadwal": data, "filter_status": filter_status})

    def post(self, request):
        dates = _upcoming_dates()
        serializer = PenjadwalanWriteSerializer(
            data=request.data,
            approved_items=_approved_items(request.user),
            valid_dates=[d["iso"] for d in dates],
            active_locations=_active_locations(),
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        self.ensure_slot_available(data["tanggal"], data["sesi"])
        with transaction.atomic():
            booking = serializer.save()
        booking = self.get_booking(request, booking.pk)
        return Response({"jadwal": self.represent(booking)}, status=status.HTTP_201_CREATED)


class JadwalDetailView(ScheduleAPIView):
    """`GET|PUT|PATCH|DELETE /api/v1/jadwal/<id>/` untuk jadwal milik pengguna."""

    def get(self, request, pk):
        return Response({"jadwal": self.represent(self.get_booking(request, pk))})

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    def delete(self, request, pk):
        booking = self.get_booking(request, pk)
        self.ensure_changeable(
            booking,
            f"Jadwal ini sudah melewati batas waktu pembatalan ({CANCEL_CUTOFF_HOURS} jam sebelum sesi).",
        )
        booking.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _update(self, request, pk, partial):
        booking = self.get_booking(request, pk)
        self.ensure_changeable(booking)
        dates = _dates_with_booking(_upcoming_dates(), booking)
        serializer = PenjadwalanWriteSerializer(
            booking,
            data=request.data,
            partial=partial,
            approved_items=_editable_items(request.user, booking),
            valid_dates=[d["iso"] for d in dates],
            active_locations=_active_locations(),
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        self.ensure_slot_available(
            data.get("tanggal", booking.tanggal),
            data.get("sesi", booking.sesi),
            exclude_pk=booking.pk,
        )
        with transaction.atomic():
            serializer.save()
        return Response({"jadwal": self.represent(self.get_booking(request, pk))})
