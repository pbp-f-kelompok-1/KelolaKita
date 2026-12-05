from django.urls import path

from accounts.api.csrf import CsrfBootstrapView


app_name = "accounts_api"

urlpatterns = [
    path("csrf/", CsrfBootstrapView.as_view(), name="csrf"),
]
