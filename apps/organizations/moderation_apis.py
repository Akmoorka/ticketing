from contextlib import contextmanager

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import Conflict

from . import moderation
from .exceptions import ModeratorRequired, OrganizationMissing, StatusUnchanged


class OrganizationStatusOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.CharField()


class BlockInputSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True)


@contextmanager
def _translate_errors():
    try:
        yield
    except ModeratorRequired:
        raise PermissionDenied("Модерация доступна только администраторам платформы.")
    except OrganizationMissing:
        raise NotFound("Не найдено.")
    except StatusUnchanged:
        raise Conflict("Из текущего статуса такой переход невозможен.", code="invalid_transition")


class OrganizationApproveApi(APIView):
    @extend_schema(request=None, responses={200: OrganizationStatusOutputSerializer}, tags=["moderation"])
    def post(self, request, organization_id):
        with _translate_errors():
            org = moderation.organization_approve(actor=request.user, organization_id=organization_id)
        return Response(OrganizationStatusOutputSerializer({"id": org.pk, "status": org.status}).data)


class OrganizationBlockApi(APIView):
    @extend_schema(
        request=BlockInputSerializer,
        responses={200: OrganizationStatusOutputSerializer},
        tags=["moderation"],
    )
    def post(self, request, organization_id):
        data = BlockInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with _translate_errors():
            org = moderation.organization_block(
                actor=request.user, organization_id=organization_id,
                reason=data.validated_data.get("reason", ""),
            )
        return Response(OrganizationStatusOutputSerializer({"id": org.pk, "status": org.status}).data)
