import re
from contextlib import contextmanager

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import Conflict, PreconditionFailed, PreconditionRequired

from . import selectors, services
from .exceptions import (
    EventNotEditable,
    EventNotFound,
    InvalidEvent,
    InvalidTransition,
    OrganizationNotApproved,
    RoleNotAllowed,
    VersionMismatch,
)

MAX_ID = 9223372036854775807


class FaqItemSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=300)
    answer = serializers.CharField(max_length=2000)


class EventCreateInputSerializer(serializers.Serializer):
    venue_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    seat_map_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    title = serializers.CharField(max_length=200)
    category = serializers.CharField(max_length=50)
    description = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    sales_start = serializers.DateTimeField(required=False, allow_null=True)
    sales_end = serializers.DateTimeField(required=False, allow_null=True)
    faq = FaqItemSerializer(many=True, required=False, max_length=20)


class EventOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    organization_id = serializers.IntegerField()
    venue_id = serializers.IntegerField()
    seat_map_id = serializers.IntegerField()
    title = serializers.CharField()
    description = serializers.CharField()
    category = serializers.CharField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    faq = FaqItemSerializer(many=True)
    currency = serializers.CharField()
    sales_start = serializers.DateTimeField(allow_null=True)
    sales_end = serializers.DateTimeField(allow_null=True)
    high_demand = serializers.BooleanField()
    status = serializers.CharField()
    moderation_comment = serializers.CharField()
    version = serializers.IntegerField()


class TicketTypeCreateInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    section_id = serializers.IntegerField(min_value=1, max_value=MAX_ID, required=False, allow_null=True)
    quantity_limit = serializers.IntegerField(min_value=1, max_value=10**9, required=False, allow_null=True)
    sales_start = serializers.DateTimeField(required=False, allow_null=True)
    sales_end = serializers.DateTimeField(required=False, allow_null=True)


class TicketTypeOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    event_id = serializers.IntegerField()
    section_id = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    price = serializers.DecimalField(max_digits=12, decimal_places=2)
    quantity_limit = serializers.IntegerField(allow_null=True)
    sales_start = serializers.DateTimeField(allow_null=True)
    sales_end = serializers.DateTimeField(allow_null=True)


class RejectInputSerializer(serializers.Serializer):
    comment = serializers.CharField(max_length=2000)


@contextmanager
def _translate_errors():
    try:
        yield
    except EventNotFound:
        raise NotFound("Не найдено.")
    except RoleNotAllowed:
        raise PermissionDenied("Недостаточно прав.")
    except InvalidEvent as exc:
        raise ValidationError({"event": [str(exc)]})
    except EventNotEditable as exc:
        raise Conflict(str(exc), code="event_not_editable")
    except InvalidTransition as exc:
        raise Conflict(str(exc), code="invalid_transition")
    except OrganizationNotApproved:
        raise Conflict("Организация ещё не одобрена.", code="organization_not_approved")
    except VersionMismatch:
        raise PreconditionFailed()


class EventCreateApi(APIView):
    @extend_schema(
        request=EventCreateInputSerializer,
        responses={201: EventOutputSerializer},
        tags=["events"],
    )
    def post(self, request, organization_id):
        data = EventCreateInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        payload = dict(data.validated_data)
        payload["faq"] = [dict(item) for item in payload.get("faq", [])]
        with _translate_errors():
            event = services.event_create(
                actor=request.user, organization_id=organization_id, **payload
            )
        return Response(EventOutputSerializer(event).data, status=status.HTTP_201_CREATED)


class TicketTypeCreateApi(APIView):
    @extend_schema(
        request=TicketTypeCreateInputSerializer,
        responses={201: TicketTypeOutputSerializer},
        tags=["events"],
    )
    def post(self, request, event_id):
        data = TicketTypeCreateInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with _translate_errors():
            ticket_type = services.ticket_type_create(
                actor=request.user, event_id=event_id, **data.validated_data
            )
        return Response(TicketTypeOutputSerializer(ticket_type).data, status=status.HTTP_201_CREATED)


class EventSubmitApi(APIView):
    @extend_schema(request=None, responses={200: EventOutputSerializer}, tags=["events"])
    def post(self, request, event_id):
        with _translate_errors():
            event = services.event_submit_for_review(actor=request.user, event_id=event_id)
        return Response(EventOutputSerializer(event).data)


class EventApproveApi(APIView):
    @extend_schema(request=None, responses={200: EventOutputSerializer}, tags=["moderation"])
    def post(self, request, event_id):
        with _translate_errors():
            event = services.event_approve(actor=request.user, event_id=event_id)
        return Response(EventOutputSerializer(event).data)


class EventRejectApi(APIView):
    @extend_schema(
        request=RejectInputSerializer, responses={200: EventOutputSerializer}, tags=["moderation"]
    )
    def post(self, request, event_id):
        data = RejectInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with _translate_errors():
            event = services.event_reject(
                actor=request.user, event_id=event_id, comment=data.validated_data["comment"]
            )
        return Response(EventOutputSerializer(event).data)


class EventUpdateInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False)
    category = serializers.CharField(max_length=50, required=False)
    description = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    starts_at = serializers.DateTimeField(required=False)
    ends_at = serializers.DateTimeField(required=False)
    sales_start = serializers.DateTimeField(required=False, allow_null=True)
    sales_end = serializers.DateTimeField(required=False, allow_null=True)
    faq = FaqItemSerializer(many=True, required=False, max_length=20)


class EventDetailOutputSerializer(EventOutputSerializer):
    ticket_types = TicketTypeOutputSerializer(many=True)
    poster_url = serializers.SerializerMethodField()
    poster_preview_url = serializers.SerializerMethodField()

    def get_poster_url(self, obj) -> str | None:
        return obj.poster.url if obj.poster else None

    def get_poster_preview_url(self, obj) -> str | None:
        return obj.poster_preview.url if obj.poster_preview else None


IF_MATCH_RE = re.compile(r'^"?(\d{1,10})"?$')


def _expected_version(request) -> int:
    raw = request.headers.get("If-Match")
    if raw is None:
        raise PreconditionRequired()
    match = IF_MATCH_RE.match(raw.strip())
    if not match:
        raise ValidationError({"if_match": ['Ожидается версия вида "3".']})
    return int(match.group(1))


def _detail_response(event):
    response = Response(EventDetailOutputSerializer(event).data)
    response["ETag"] = f'"{event.version}"'
    return response


class EventDetailApi(APIView):
    def get_permissions(self):
        return [AllowAny()] if self.request.method == "GET" else [IsAuthenticated()]

    @extend_schema(responses={200: EventDetailOutputSerializer}, tags=["events"])
    def get(self, request, event_id):
        event = selectors.event_visible_to(viewer=request.user, event_id=event_id)
        if event is None:
            raise NotFound("Не найдено.")
        return _detail_response(event)

    @extend_schema(
        request=EventUpdateInputSerializer,
        responses={200: EventDetailOutputSerializer},
        tags=["events"],
    )
    def patch(self, request, event_id):
        expected = _expected_version(request)
        data = EventUpdateInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        changes = dict(data.validated_data)
        if "faq" in changes:
            changes["faq"] = [dict(item) for item in changes["faq"]]
        with _translate_errors():
            event = services.event_update(
                actor=request.user, event_id=event_id, expected_version=expected, changes=changes
            )
        return _detail_response(event)


class EventCancelApi(APIView):
    @extend_schema(request=None, responses={202: EventDetailOutputSerializer}, tags=["events"])
    def post(self, request, event_id):
        with _translate_errors():
            event = services.event_cancel(actor=request.user, event_id=event_id)
        response = _detail_response(event)
        response.status_code = status.HTTP_202_ACCEPTED
        return response
