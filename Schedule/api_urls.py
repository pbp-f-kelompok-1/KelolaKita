from django.urls import path

from Schedule import api_views


app_name = "schedule_api"

urlpatterns = [
    path("", api_views.JadwalListView.as_view(), name="list"),
    path("opsi/", api_views.JadwalOptionsView.as_view(), name="options"),
    path("<int:pk>/", api_views.JadwalDetailView.as_view(), name="detail"),
]
