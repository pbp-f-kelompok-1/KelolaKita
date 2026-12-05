from django.urls import path

from accounts.api.csrf import CsrfBootstrapView
from accounts.api.registration import RegistrationView


app_name = "accounts_api"

urlpatterns = [
    path("csrf/", CsrfBootstrapView.as_view(), name="csrf"),
    path("register/", RegistrationView.as_view(), name="register"),
]
