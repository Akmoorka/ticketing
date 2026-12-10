from contextlib import contextmanager

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors, services
from .constants import (
    MAX_ROWS_PER_SECTION,
    MAX_SECTIONS_PER_MAP,
    MAX_SEATS_PER_ROW,
    MAX_STANDING_CAPACITY,
)
from .exceptions import InvalidSeatMap, RoleNotAllowed, VenueNotFound
from .models import Section, validate_timezone


class VenueCreateInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    address = serializers.CharField(max_length=300)
    city = serializers.CharField(max_length=100)
    timezone = serializers.CharField(max_length=64, validators=[validate_timezone])


class VenueOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    organization_id = serializers.IntegerField()
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    timezone = serializers.CharField()


class RowInputSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=10)
    seats = serializers.IntegerField(min_value=1, max_value=MAX_SEATS_PER_ROW)


class SectionInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    kind = serializers.ChoiceField(choices=Section.Kind.choices)
    capacity = serializers.IntegerField(
        min_value=1, max_value=MAX_STANDING_CAPACITY, required=False
    )
    rows = RowInputSerializer(many=True, required=False, max_length=MAX_ROWS_PER_SECTION)

    def validate(self, attrs):
        if attrs["kind"] == Section.Kind.STANDING:
            if "capacity" not in attrs:
                raise serializers.ValidationError({"capacity": "Для танцпола нужна вместимость."})
            if attrs.get("rows"):
                raise serializers.ValidationError({"rows": "У танцпола рядов нет."})
        else:
            if not attrs.get("rows"):
                raise serializers.ValidationError({"rows": "Для секции с местами нужны ряды."})
            if "capacity" in attrs:
                raise serializers.ValidationError(
                    {"capacity": "У секции с местами вместимость не задаётся."}
                )
        return attrs


class SeatMapCreateInputSerializer(serializers.Serializer):
    sections = SectionInputSerializer(many=True, allow_empty=False, max_length=MAX_SECTIONS_PER_MAP)


class SectionOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    kind = serializers.CharField()
    capacity = serializers.IntegerField(allow_null=True)
    seats_count = serializers.IntegerField()


class SeatMapOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    venue_id = serializers.IntegerField()
    version = serializers.IntegerField()
    frozen_at = serializers.DateTimeField(allow_null=True)
    total_seats = serializers.IntegerField()
    sections = SectionOutputSerializer(many=True)


@contextmanager
def _translate_errors():
    try:
        yield
    except VenueNotFound:
        raise NotFound("Не найдено.")
    except RoleNotAllowed:
        raise PermissionDenied("Площадками и схемами управляют owner и manager.")
    except InvalidSeatMap as exc:
        raise ValidationError({"sections": [str(exc)]})


class VenueCreateApi(APIView):
    @extend_schema(
        request=VenueCreateInputSerializer,
        responses={201: VenueOutputSerializer},
        tags=["venues"],
    )
    def post(self, request, organization_id):
        data = VenueCreateInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with _translate_errors():
            venue = services.venue_create(
                actor=request.user, organization_id=organization_id, **data.validated_data
            )
        out = VenueOutputSerializer(
            {
                "id": venue.pk,
                "organization_id": venue.organization_id,
                "name": venue.name,
                "address": venue.address,
                "city": venue.city,
                "timezone": venue.timezone,
            }
        )
        return Response(out.data, status=status.HTTP_201_CREATED)


class SeatMapCreateApi(APIView):
    @extend_schema(
        request=SeatMapCreateInputSerializer,
        responses={201: SeatMapOutputSerializer},
        tags=["venues"],
    )
    def post(self, request, venue_id):
        data = SeatMapCreateInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with _translate_errors():
            seat_map = services.seat_map_create(
                actor=request.user, venue_id=venue_id, sections=data.validated_data["sections"]
            )
        out = SeatMapOutputSerializer(selectors.seat_map_summary(seat_map))
        return Response(out.data, status=status.HTTP_201_CREATED)
