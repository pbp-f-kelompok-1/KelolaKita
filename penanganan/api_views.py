from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from accounts.models import Profile

from .models import Pemeriksaan
from .permissions import CanAccessSubmissionApi, user_has_role
from .serializers import PemeriksaanSerializer


def _visible_submissions_to(user):
    submissions = Pemeriksaan.objects.all()
    if user_has_role(user, Profile.Role.MANAGER):
        return submissions
    return submissions.filter(pengguna=user)


@api_view(["GET", "POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([CanAccessSubmissionApi])
def pemeriksaan_list(request):
    if request.method == "GET":
        pemeriksaan = _visible_submissions_to(request.user)
        serializer = PemeriksaanSerializer(pemeriksaan, many=True, context=_ctx(request))
        return Response(serializer.data)

    serializer = PemeriksaanSerializer(data=request.data, context=_ctx(request))
    if serializer.is_valid():
        serializer.save(pengguna=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@authentication_classes([SessionAuthentication])
@permission_classes([CanAccessSubmissionApi])
def pemeriksaan_detail(request, pk):
    pemeriksaan = get_object_or_404(
        _visible_submissions_to(request.user),
        pk=pk,
    )

    if request.method == "GET":
        serializer = PemeriksaanSerializer(pemeriksaan, context=_ctx(request))
        return Response(serializer.data)

    if not CanAccessSubmissionApi().has_object_permission(
        request,
        None,
        pemeriksaan,
    ):
        raise PermissionDenied

    if request.method == "PUT":
        serializer = PemeriksaanSerializer(pemeriksaan, data=request.data, context=_ctx(request))
    elif request.method == "PATCH":
        serializer = PemeriksaanSerializer(
            pemeriksaan,
            data=request.data,
            partial=True,
            context=_ctx(request),
        )
    else:
        pemeriksaan.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

def _ctx(request):
    return {
        "request": request,
        "is_manager": user_has_role(request.user, Profile.Role.MANAGER),
    }