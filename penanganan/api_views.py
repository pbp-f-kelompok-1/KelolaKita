from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .models import Pemeriksaan
from .permissions import CanManageSubmissionApi, IsManager
from .serializers import PemeriksaanSerializer


@api_view(["GET", "POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([CanManageSubmissionApi])
def pemeriksaan_list(request):
    is_manager = IsManager().has_permission(request, None)
    context = {"request": request, "is_manager": is_manager}

    if request.method == "GET":
        pemeriksaan = Pemeriksaan.objects.all()
        if not is_manager:
            pemeriksaan = pemeriksaan.filter(pengguna=request.user)
        serializer = PemeriksaanSerializer(
            pemeriksaan,
            many=True,
            context=context,
        )
        return Response(serializer.data)

    serializer = PemeriksaanSerializer(data=request.data, context=context)
    if serializer.is_valid():
        serializer.save(pengguna=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@authentication_classes([SessionAuthentication])
@permission_classes([CanManageSubmissionApi])
def pemeriksaan_detail(request, pk):
    is_manager = IsManager().has_permission(request, None)
    queryset = Pemeriksaan.objects.all()
    if not is_manager:
        queryset = queryset.filter(pengguna=request.user)
    pemeriksaan = get_object_or_404(queryset, pk=pk)

    permission = CanManageSubmissionApi()
    if not permission.has_object_permission(request, None, pemeriksaan):
        raise PermissionDenied

    context = {"request": request, "is_manager": is_manager}

    if request.method == "GET":
        serializer = PemeriksaanSerializer(pemeriksaan, context=context)
        return Response(serializer.data)

    if request.method == "PUT":
        serializer = PemeriksaanSerializer(
            pemeriksaan,
            data=request.data,
            context=context,
        )
    elif request.method == "PATCH":
        serializer = PemeriksaanSerializer(
            pemeriksaan,
            data=request.data,
            partial=True,
            context=context,
        )
    else:
        pemeriksaan.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)