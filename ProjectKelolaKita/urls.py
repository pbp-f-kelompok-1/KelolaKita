""" 
URL configuration for ProjectKelolaKita project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.urls import re_path
from django.views.static import serve

from ProjectKelolaKita.views import (
    create_location,
    delete_location,
    landing_page,
    location_detail,
    show_location,
    update_location,
)
from education.views import ARTICLE_IMAGE_PREFIX, article_image
from penanganan.views import serve_penanganan_photo


urlpatterns = [
    path('admin/', admin.site.urls),
    path('', landing_page, name='landing_page'),
    path('locations/api/', include('Location.urls', namespace='Location')),
    path('locations/', show_location, name='show_location'),
    path('locations/add/', create_location, name='create_location'),
    path(
        'locations/<uuid:location_id>/delete/',
        delete_location,
        name='delete_location',
    ),
    path(
        'location/<uuid:pk>/',
        location_detail,
        name='location_detail',
    ),
    path(
        'locations/<uuid:location_id>/update/',
        update_location,
        name='update_location',
    ),

    path('jadwal/', include('Schedule.urls')),
    path('api/v1/jadwal/', include('Schedule.api_urls')),
    path('accounts/', include('accounts.urls')),
    path('api/v1/accounts/', include('accounts.api_urls')),
    path('pengajuan/', include('penanganan.urls')),
    path('api/v1/', include('penanganan.api_urls')),
    path('api/education/', include('education.api_urls')),
    path('edukasi/', include('education.urls')),
]

if settings.DEBUG:
    # URL django_browser_reload hanya disertakan saat DEBUG.
    urlpatterns += [
        path("__reload__/", include("django_browser_reload.urls")),
    ]

# WhiteNoise menyajikan static, bukan media upload. Bentuk URL media tetap
# dipertahankan, tetapi hanya gambar yang terdaftar di Article yang dilayani,
# dan hanya jika artikelnya boleh diakses publik.
urlpatterns += [
    path(
        f"{settings.MEDIA_URL.strip('/')}/static/img/<path:path>",
        serve_penanganan_photo,
        {"storage_prefix": "static/img/"},
        name="penanganan_photo",
    ),
    path(
        f"{settings.MEDIA_URL.strip('/')}/foto_pemeriksaan/<path:path>",
        serve_penanganan_photo,
        {"storage_prefix": "foto_pemeriksaan/"},
        name="penanganan_legacy_photo",
    ),
    path(
        f"{settings.MEDIA_URL.strip('/')}/{ARTICLE_IMAGE_PREFIX}<path:path>",
        article_image,
        name="article_image",
    )
]

urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', serve, {
        'document_root': settings.MEDIA_ROOT,
    }),
]