from django.utils import timezone
from rest_framework import serializers

from Location.models import Location
from education.models import Article, Distribution, Event


def _absolute_cover_url(serializer, obj):
    request = serializer.context.get("request")
    return request.build_absolute_uri(obj.cover["src"]) if request else obj.cover["src"]


class ArticleSerializer(serializers.ModelSerializer):
    cover_url = serializers.SerializerMethodField()

    def get_cover_url(self, article):
        return _absolute_cover_url(self, article)

    class Meta:
        model = Article
        fields = (
            "slug",
            "title",
            "summary",
            "category",
            "category_label",
            "published_at",
            "read_minutes",
            "cover_url",
        )


class ArticleDetailSerializer(ArticleSerializer):
    class Meta(ArticleSerializer.Meta):
        fields = (*ArticleSerializer.Meta.fields, "body")


class EventSerializer(serializers.ModelSerializer):
    cover_url = serializers.SerializerMethodField()
    location_name = serializers.CharField(source="location.name")
    location_address = serializers.CharField(source="location.address")
    location_city = serializers.CharField(source="location.city")
    location_category = serializers.CharField(source="location.get_category_display")
    location_latitude = serializers.FloatField(source="location.latitude", read_only=True)
    location_longitude = serializers.FloatField(source="location.longitude", read_only=True)

    def get_cover_url(self, event):
        return _absolute_cover_url(self, event)

    class Meta:
        model = Event
        fields = (
            "id",
            "title",
            "description",
            "start_at",
            "end_at",
            "cover_url",
            "location_name",
            "location_address",
            "location_city",
            "location_category",
            "location_latitude",
            "location_longitude",
        )


class DistributionSerializer(serializers.ModelSerializer):
    cover_url = serializers.SerializerMethodField()
    destination_name = serializers.CharField(source="destination.name")
    destination_category = serializers.CharField(source="destination.get_category_display")

    def get_cover_url(self, distribution):
        return _absolute_cover_url(self, distribution)

    class Meta:
        model = Distribution
        fields = (
            "id",
            "item_name",
            "description",
            "quantity",
            "distributed_at",
            "cover_url",
            "destination_name",
            "destination_category",
        )


class PartnerLocationSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display")
    latitude = serializers.FloatField(read_only=True)
    longitude = serializers.FloatField(read_only=True)

    class Meta:
        model = Location
        fields = (
            "id",
            "name",
            "category",
            "category_label",
            "description",
            "address",
            "city",
            "province",
            "open_hours",
            "contact_person",
            "latitude",
            "longitude",
        )


class StaffLocationOptionSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    latitude = serializers.FloatField(read_only=True)
    longitude = serializers.FloatField(read_only=True)

    class Meta:
        model = Location
        fields = (
            "id",
            "name",
            "category",
            "category_label",
            "is_active",
            "address",
            "city",
            "province",
            "latitude",
            "longitude",
        )


def _require_non_blank(value):
    cleaned = value.strip()
    if not cleaned:
        raise serializers.ValidationError("Bidang ini wajib diisi.")
    return cleaned


class StaffArticleSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(read_only=True)
    category_label = serializers.CharField(read_only=True)
    read_minutes = serializers.IntegerField(read_only=True)
    cover_url = serializers.SerializerMethodField()
    image = serializers.ImageField(required=False, allow_null=True, write_only=True)
    published_at = serializers.DateTimeField(required=False, default=timezone.now)

    def get_cover_url(self, article):
        return _absolute_cover_url(self, article)

    def validate_title(self, value):
        return _require_non_blank(value)

    def validate_summary(self, value):
        return _require_non_blank(value)

    def validate_body(self, value):
        return _require_non_blank(value)

    class Meta:
        model = Article
        fields = (
            "id",
            "slug",
            "title",
            "summary",
            "body",
            "category",
            "category_label",
            "image",
            "is_published",
            "published_at",
            "read_minutes",
            "cover_url",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "slug", "category_label", "read_minutes", "cover_url", "created_at", "updated_at")


class StaffEventSerializer(serializers.ModelSerializer):
    location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.all())
    location_name = serializers.CharField(source="location.name", read_only=True)
    location_address = serializers.CharField(source="location.address", read_only=True)
    location_city = serializers.CharField(source="location.city", read_only=True)
    location_latitude = serializers.FloatField(source="location.latitude", read_only=True)
    location_longitude = serializers.FloatField(source="location.longitude", read_only=True)
    image = serializers.ImageField(required=False, allow_null=True, write_only=True)
    cover_url = serializers.SerializerMethodField()

    def get_cover_url(self, event):
        return _absolute_cover_url(self, event)

    def validate_title(self, value):
        return _require_non_blank(value)

    def validate(self, attrs):
        start_at = attrs.get("start_at", getattr(self.instance, "start_at", None))
        end_at = attrs.get("end_at", getattr(self.instance, "end_at", None))
        if start_at and end_at and end_at < start_at:
            raise serializers.ValidationError(
                {"end_at": "Waktu selesai tidak boleh lebih awal daripada waktu mulai."}
            )
        location = attrs.get("location")
        if location is not None and not location.is_active:
            if self.instance is None or location.pk != self.instance.location_id:
                raise serializers.ValidationError({"location": "Pilih lokasi yang masih aktif."})
        return attrs

    class Meta:
        model = Event
        fields = (
            "id",
            "title",
            "description",
            "start_at",
            "end_at",
            "location",
            "location_name",
            "location_address",
            "location_city",
            "location_latitude",
            "location_longitude",
            "image",
            "cover_url",
            "is_published",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "location_name",
            "location_address",
            "location_city",
            "location_latitude",
            "location_longitude",
            "cover_url",
            "created_at",
            "updated_at",
        )


class StaffDistributionSerializer(serializers.ModelSerializer):
    destination = serializers.PrimaryKeyRelatedField(queryset=Location.objects.all())
    destination_name = serializers.CharField(source="destination.name", read_only=True)
    destination_category = serializers.CharField(source="destination.get_category_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    image = serializers.ImageField(required=False, allow_null=True, write_only=True)
    cover_url = serializers.SerializerMethodField()

    def get_cover_url(self, distribution):
        return _absolute_cover_url(self, distribution)

    def validate_item_name(self, value):
        return _require_non_blank(value)

    def validate_quantity(self, value):
        if value < 1:
            raise serializers.ValidationError("Jumlah minimal 1.")
        return value

    def validate(self, attrs):
        destination = attrs.get("destination", getattr(self.instance, "destination", None))
        if destination is not None:
            if destination.category not in (
                Location.Category.panti_asuhan,
                Location.Category.komunitas,
            ):
                raise serializers.ValidationError(
                    {"destination": "Tujuan penyaluran harus berupa panti asuhan atau komunitas."}
                )
            if "destination" in attrs and not destination.is_active:
                if self.instance is None or destination.pk != self.instance.destination_id:
                    raise serializers.ValidationError(
                        {"destination": "Pilih tujuan penyaluran yang masih aktif."}
                    )
        status = attrs.get("status", getattr(self.instance, "status", Distribution.Status.planned))
        distributed_at = attrs.get("distributed_at", getattr(self.instance, "distributed_at", None))
        if status == Distribution.Status.delivered and not distributed_at:
            raise serializers.ValidationError(
                {"distributed_at": "Tanggal penyaluran wajib diisi untuk status Tersalurkan."}
            )
        return attrs

    class Meta:
        model = Distribution
        fields = (
            "id",
            "item_name",
            "description",
            "quantity",
            "destination",
            "destination_name",
            "destination_category",
            "image",
            "cover_url",
            "status",
            "status_label",
            "distributed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "destination_name",
            "destination_category",
            "cover_url",
            "status_label",
            "created_at",
            "updated_at",
        )
