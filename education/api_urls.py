from django.db.models import Count, Sum
from django.urls import path
from django.utils import timezone
from rest_framework import generics
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer

from Location.models import Location
from education.models import Article
from education.serializers import (
    ArticleDetailSerializer,
    ArticleSerializer,
    DistributionSerializer,
    EventSerializer,
    PartnerLocationSerializer,
)
from education.views import public_distributions, published_events


class PublicReadAPI:
    authentication_classes = ()
    permission_classes = (AllowAny,)
    renderer_classes = (JSONRenderer,)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        # These routes expose only public, anonymous data to Flutter Web.
        response["Access-Control-Allow-Origin"] = "*"
        return response


class EducationPagination(PageNumberPagination):
    page_size = 20


class ArticleList(PublicReadAPI, generics.ListAPIView):
    serializer_class = ArticleSerializer
    pagination_class = EducationPagination

    def get_queryset(self):
        queryset = Article.objects.published()
        query = self.request.query_params.get("q", "").strip()[:100]
        category = self.request.query_params.get("category", "").strip()
        if query:
            queryset = queryset.filter(title__icontains=query)
        if category in Article.Category.values:
            queryset = queryset.filter(category=category)
        return queryset.order_by("-published_at", "-pk")


class ArticleDetail(PublicReadAPI, generics.RetrieveAPIView):
    lookup_field = "slug"
    serializer_class = ArticleDetailSerializer

    def get_queryset(self):
        return Article.objects.published()


class EventList(PublicReadAPI, generics.ListAPIView):
    serializer_class = EventSerializer
    pagination_class = EducationPagination

    def get_queryset(self):
        return published_events().filter(start_at__gte=timezone.now()).order_by("start_at", "pk")


class EventDetail(PublicReadAPI, generics.RetrieveAPIView):
    serializer_class = EventSerializer

    def get_queryset(self):
        return published_events()


class DistributionList(PublicReadAPI, generics.ListAPIView):
    serializer_class = DistributionSerializer
    pagination_class = EducationPagination

    def get_queryset(self):
        return public_distributions().order_by("-distributed_at", "-pk")

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        summary = self.get_queryset().aggregate(
            total_records=Count("id"),
            total_quantity=Sum("quantity"),
            total_destinations=Count("destination", distinct=True),
        )
        response.data["stats"] = {
            "total_records": summary["total_records"] or 0,
            "total_quantity": summary["total_quantity"] or 0,
            "total_destinations": summary["total_destinations"] or 0,
        }
        return response


class PartnerList(PublicReadAPI, generics.ListAPIView):
    serializer_class = PartnerLocationSerializer
    pagination_class = EducationPagination

    def get_queryset(self):
        partner_categories = (Location.Category.panti_asuhan, Location.Category.komunitas)
        queryset = Location.objects.filter(
            is_active=True,
            category__in=partner_categories,
        )
        query = self.request.query_params.get("q", "").strip()[:100]
        category = self.request.query_params.get("category", "").strip()
        if query:
            queryset = queryset.filter(name__icontains=query)
        if category in partner_categories:
            queryset = queryset.filter(category=category)
        return queryset.order_by("name", "pk")


urlpatterns = [
    path("articles/", ArticleList.as_view(), name="education_api_articles"),
    path("articles/<slug:slug>/", ArticleDetail.as_view(), name="education_api_article"),
    path("events/", EventList.as_view(), name="education_api_events"),
    path("events/<int:pk>/", EventDetail.as_view(), name="education_api_event"),
    path("distributions/", DistributionList.as_view(), name="education_api_distributions"),
    path("partners/", PartnerList.as_view(), name="education_api_partners"),
]
