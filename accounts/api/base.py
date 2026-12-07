from django.middleware.csrf import get_token
from rest_framework import exceptions
from rest_framework.authentication import CSRFCheck, SessionAuthentication
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView


class AlreadyAuthenticated(exceptions.APIException):
    status_code = 409
    default_detail = "An account is already signed in."
    default_code = "already_authenticated"


class InvalidCredentials(exceptions.APIException):
    status_code = 403
    default_detail = "Invalid username or password."
    default_code = "invalid_credentials"


class CsrfFailure(exceptions.APIException):
    status_code = 403
    default_detail = "CSRF validation failed."
    default_code = "csrf_failed"


class AccountIntegrityError(exceptions.APIException):
    status_code = 500
    default_detail = "Account data is unavailable."
    default_code = "account_integrity_error"


def require_csrf(request):
    """SessionAuthentication skips CSRF for anonymous requests; public writes cannot."""
    django_request = request._request
    check = CSRFCheck(lambda request: None)
    check.process_request(django_request)
    if check.process_view(django_request, None, (), {}):
        raise CsrfFailure()


def fresh_csrf_token(request):
    return get_token(request._request)


class AccountAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        response["Pragma"] = "no-cache"
        return response

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if isinstance(exc, exceptions.ValidationError):
            response.data = {"code": "validation_error", "errors": exc.detail}
        elif isinstance(exc, exceptions.ParseError):
            response.data = {"code": "malformed_request", "detail": "Invalid JSON request."}
        elif isinstance(exc, exceptions.MethodNotAllowed):
            response.data = {"code": "method_not_allowed", "detail": "Method not allowed."}
        elif isinstance(exc, exceptions.NotAuthenticated):
            response.data = {"code": "authentication_required", "detail": "Authentication required."}
        elif isinstance(exc, exceptions.PermissionDenied):
            code = "csrf_failed" if str(exc.detail).startswith("CSRF Failed:") else "permission_denied"
            response.data = {"code": code, "detail": "CSRF validation failed." if code == "csrf_failed" else "Permission denied."}
        elif isinstance(exc, exceptions.APIException):
            response.data = {"code": exc.get_codes(), "detail": str(exc.detail)}
        return response
