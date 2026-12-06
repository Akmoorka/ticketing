from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.views import APIView

from . import services
from .apis import EventDetailOutputSerializer, _detail_response, _translate_errors


class PosterInputSerializer(serializers.Serializer):
    file = serializers.FileField()


class PosterApi(APIView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={"multipart/form-data": PosterInputSerializer},
        responses={200: EventDetailOutputSerializer},
        tags=["events"],
    )
    def post(self, request, event_id):
        data = PosterInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with _translate_errors():
            event = services.event_poster_set(
                actor=request.user, event_id=event_id, uploaded_file=data.validated_data["file"]
            )
        return _detail_response(event)
