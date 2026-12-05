from rest_framework import serializers

from Location.models import Location
from education.models import Article, Distribution, Event


class ArticleSerializer(serializers.ModelSerializer):
    cover_url = serializers.SerializerMethodField()

    def get_cover_url(self, article):
        return self.context["request"].build_absolute_uri(article.cover["src"])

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
    location_name = serializers.CharField(source="location.name")
    location_address = serializers.CharField(source="location.address")
    location_city = serializers.CharField(source="location.city")
    location_category = serializers.CharField(source="location.get_category_display")

    class Meta:
        model = Event
        fields = (
            "id",
            "title",
            "description",
            "start_at",
            "end_at",
            "location_name",
            "location_address",
            "location_city",
            "location_category",
        )


class DistributionSerializer(serializers.ModelSerializer):
    destination_name = serializers.CharField(source="destination.name")
    destination_category = serializers.CharField(source="destination.get_category_display")

    class Meta:
        model = Distribution
        fields = (
            "id",
            "item_name",
            "description",
            "quantity",
            "distributed_at",
            "destination_name",
            "destination_category",
        )


class PartnerLocationSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display")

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
        )
