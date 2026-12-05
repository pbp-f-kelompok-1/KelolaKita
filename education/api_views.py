import re
import uuid

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from rest_framework import generics
from rest_framework.authentication import SessionAuthentication
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from Location.models import Location
from education.models import Article, Distribution, Event
from education.serializers import (
    ArticleDetailSerializer,
    ArticleSerializer,
    DistributionSerializer,
    EventSerializer,
    PartnerLocationSerializer,
    StaffArticleSerializer,
    StaffDistributionSerializer,
    StaffEventSerializer,
    StaffLocationOptionSerializer,
)
from education.views import public_distributions, published_events

PARTNER_CATEGORIES = (Location.Category.panti_asuhan, Location.Category.komunitas)
LOCALHOST_ORIGIN_RE = re.compile(r"https?://(localhost|127\.0\.0\.1)(:[0-9]{1,5})?")


class IsActiveStaff(BasePermission):
    """Membatasi akses endpoint pengelolaan pada staff aktif."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.is_staff)


class PublicReadAPI:
    authentication_classes = ()
    permission_classes = (AllowAny,)
    renderer_classes = (JSONRenderer,)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        # These routes expose only public, anonymous data to Flutter Web.
        response["Access-Control-Allow-Origin"] = "*"
        return response


class CredentialedCorsMixin:
    """Mengizinkan CORS berkredensial hanya untuk origin lokal atau tepercaya."""

    def _allowed_origin(self, request):
        origin = request.headers.get("Origin", "").strip()
        if not origin:
            return None
        if origin in getattr(settings, "CSRF_TRUSTED_ORIGINS", []):
            return origin
        if LOCALHOST_ORIGIN_RE.fullmatch(origin):
            return origin
        return None

    def _apply_cors(self, request, response):
        origin = self._allowed_origin(request)
        if origin:
            response["Access-Control-Allow-Origin"] = origin
            response["Access-Control-Allow-Credentials"] = "true"
            response["Access-Control-Allow-Headers"] = "Content-Type, X-CSRFToken, X-Requested-With"
            response["Access-Control-Allow-Methods"] = "GET, POST, PATCH, PUT, DELETE, OPTIONS"
        patch_vary_headers(response, ("Origin",))
        return response

    def dispatch(self, request, *args, **kwargs):
        if request.method == "OPTIONS":
            return self._apply_cors(request, HttpResponse(status=204))
        return super().dispatch(request, *args, **kwargs)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        return self._apply_cors(request, response)


class StaffAPI(CredentialedCorsMixin):
    authentication_classes = (SessionAuthentication,)
    permission_classes = (IsActiveStaff,)
    renderer_classes = (JSONRenderer,)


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
        queryset = Location.objects.filter(
            is_active=True,
            category__in=PARTNER_CATEGORIES,
        )
        query = self.request.query_params.get("q", "").strip()[:100]
        category = self.request.query_params.get("category", "").strip()
        if query:
            queryset = queryset.filter(name__icontains=query)
        if category in PARTNER_CATEGORIES:
            queryset = queryset.filter(category=category)
        return queryset.order_by("name", "pk")


class StaffStatusView(CredentialedCorsMixin, APIView):
    authentication_classes = (SessionAuthentication,)
    permission_classes = (AllowAny,)
    renderer_classes = (JSONRenderer,)

    def get(self, request):
        user = request.user
        is_staff = bool(user.is_authenticated and user.is_active and user.is_staff)
        return Response(
            {
                "authenticated": bool(user.is_authenticated),
                "is_staff": is_staff,
                "username": user.get_username() if user.is_authenticated else "",
            }
        )


class StaffLocationList(StaffAPI, generics.ListAPIView):
    serializer_class = StaffLocationOptionSerializer
    pagination_class = None

    def get_queryset(self):
        scope = self.request.query_params.get("scope", "").strip()
        include_raw = self.request.query_params.get("include", "").strip()
        include_id = None
        if include_raw:
            try:
                include_id = uuid.UUID(include_raw)
            except ValueError:
                include_id = None

        base = Location.objects.all()
        if scope == "partners":
            base = base.filter(category__in=PARTNER_CATEGORIES)
        active_filter = Q(is_active=True)
        if include_id is not None:
            active_filter |= Q(pk=include_id)
        return base.filter(active_filter).order_by("name", "pk")


class StaffArticleListCreate(StaffAPI, generics.ListCreateAPIView):
    serializer_class = StaffArticleSerializer
    pagination_class = EducationPagination

    def get_queryset(self):
        return Article.objects.all().order_by("-updated_at", "-pk")


class StaffArticleDetail(StaffAPI, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffArticleSerializer

    def get_queryset(self):
        return Article.objects.all()


class StaffEventListCreate(StaffAPI, generics.ListCreateAPIView):
    serializer_class = StaffEventSerializer
    pagination_class = EducationPagination

    def get_queryset(self):
        return Event.objects.select_related("location").order_by("start_at", "pk")


class StaffEventDetail(StaffAPI, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffEventSerializer

    def get_queryset(self):
        return Event.objects.select_related("location")


class StaffDistributionListCreate(StaffAPI, generics.ListCreateAPIView):
    serializer_class = StaffDistributionSerializer
    pagination_class = EducationPagination

    def get_queryset(self):
        return Distribution.objects.select_related("destination").order_by("-created_at", "-pk")


class StaffDistributionDetail(StaffAPI, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffDistributionSerializer

    def get_queryset(self):
        return Distribution.objects.select_related("destination")
