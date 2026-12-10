from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import availability, selectors


class AvailabilitySectionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    kind = serializers.CharField()
    free = serializers.IntegerField()
    taken_seat_ids = serializers.ListField(child=serializers.IntegerField(), required=False)


class AvailabilitySerializer(serializers.Serializer):
    event_id = serializers.IntegerField()
    as_of = serializers.DateTimeField()
    sections = AvailabilitySectionSerializer(many=True)


class AvailabilityApi(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: AvailabilitySerializer}, tags=["events"])
    def get(self, request, event_id):
        event = selectors.event_visible_to(viewer=request.user, event_id=event_id)
        if event is None:
            raise NotFound("Не найдено.")
        return Response(AvailabilitySerializer(availability.event_availability(event)).data)
