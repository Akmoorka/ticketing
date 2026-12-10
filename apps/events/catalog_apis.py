from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from . import selectors
from .cards import EventCardSerializer, cards_for
from .pagination import ORDERING_CHOICES, CatalogCursorPagination


class CatalogQuerySerializer(serializers.Serializer):
    q = serializers.CharField(max_length=100, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    category = serializers.CharField(max_length=50, required=False, allow_blank=True)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    price_max = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False)
    available = serializers.BooleanField(required=False, allow_null=True)
    ordering = serializers.ChoiceField(choices=ORDERING_CHOICES, required=False)


class CatalogPageSerializer(serializers.Serializer):
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = EventCardSerializer(many=True)


def _day_start(day):
    return datetime.combine(day, time.min, tzinfo=dt_timezone.utc)


def _day_after(day):
    try:
        return _day_start(day + timedelta(days=1))
    except OverflowError:
        return None


class CatalogApi(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[CatalogQuerySerializer],
        responses={200: CatalogPageSerializer},
        tags=["catalog"],
    )
    def get(self, request):
        params = CatalogQuerySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        f = params.validated_data
        date_from, date_to = f.get("date_from"), f.get("date_to")
        queryset = selectors.catalog_queryset(
            q=(f.get("q") or "").strip() or None,
            city=(f.get("city") or "").strip() or None,
            category=(f.get("category") or "").strip() or None,
            starts_from=_day_start(date_from) if date_from else None,
            starts_before=_day_after(date_to) if date_to else None,
            price_max=f.get("price_max"),
            available=f.get("available"),
        )
        paginator = CatalogCursorPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(cards_for(page))
