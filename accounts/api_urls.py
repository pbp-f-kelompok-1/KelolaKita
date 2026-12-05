from django.urls import path

from accounts.api.csrf import CsrfBootstrapView
from accounts.api.deactivation import DeactivationView
from accounts.api.login import LoginView
from accounts.api.logout import LogoutView
from accounts.api.me import CurrentAccountView
from accounts.api.password import PasswordChangeView
from accounts.api.registration import RegistrationView


app_name = "accounts_api"

urlpatterns = [
    path("csrf/", CsrfBootstrapView.as_view(), name="csrf"),
    path("register/", RegistrationView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("me/", CurrentAccountView.as_view(), name="me"),
    path("me/password/", PasswordChangeView.as_view(), name="password"),
    path("me/deactivate/", DeactivationView.as_view(), name="deactivate"),
]
