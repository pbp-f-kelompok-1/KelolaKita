from rest_framework import serializers
from django.db import transaction
from django.utils.html import strip_tags

from .models import Pemeriksaan, FotoBarang

MAX_FOTO_BYTES = 5 * 1024 * 1024


class FotoBarangSerializer(serializers.ModelSerializer):
    class Meta:
        model = FotoBarang
        fields = ("id", "gambar", "diunggah_pada")


class PemeriksaanSerializer(serializers.ModelSerializer):
    pengguna = serializers.PrimaryKeyRelatedField(read_only=True)
    foto_barang = FotoBarangSerializer(many=True, read_only=True)
    foto = serializers.ImageField(write_only=True, required=False)

    def get_fields(self):
        fields = super().get_fields()
        if not self.context.get("is_manager", False):
            for name in (
                "kategori_penanganan",
                "rekomendasi_penanganan",
                "mitra_rekomendasi",
            ):
                fields[name].read_only = True
        return fields

    def validate_nama_barang(self, value):
        value = strip_tags(value).strip()
        if not value:
            raise serializers.ValidationError("Nama barang tidak boleh kosong.")
        return value

    def validate_kategori_barang(self, value):
        value = strip_tags(value).strip()
        if not value:
            raise serializers.ValidationError("Kategori barang tidak boleh kosong.")
        return value

    def validate_catatan_tambahan(self, value):
        if value is None:
            return value
        return strip_tags(value).strip()

    def validate_rekomendasi_penanganan(self, value):
        if value is None:
            return value
        return strip_tags(value).strip()

    def validate_mitra_rekomendasi(self, value):
        if value is None:
            return value
        return strip_tags(value).strip()

    def validate_foto(self, value):
        if value.size > MAX_FOTO_BYTES:
            raise serializers.ValidationError("Ukuran foto maksimal 5 MB.")
        return value

    @transaction.atomic
    def create(self, validated_data):
        foto = validated_data.pop("foto", None)
        pemeriksaan = super().create(validated_data)
        if foto:
            FotoBarang.objects.create(pemeriksaan=pemeriksaan, gambar=foto)
        return pemeriksaan

    @transaction.atomic
    def update(self, instance, validated_data):
        foto = validated_data.pop("foto", None)
        instance = super().update(instance, validated_data)
        if foto:
            FotoBarang.objects.create(pemeriksaan=instance, gambar=foto)
        return instance

    class Meta:
        model = Pemeriksaan
        fields = (
            "id",
            "pengguna",
            "nama_barang",
            "kategori_barang",
            "kondisi_barang",
            "catatan_tambahan",
            "kategori_penanganan",
            "rekomendasi_penanganan",
            "mitra_rekomendasi",
            "foto_barang",
            "foto",
            "created_at",
            "updated_at",
        )