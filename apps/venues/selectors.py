from django.db.models import Count


def seat_map_summary(seat_map) -> dict:
    """Схема без самих мест: секции и их размеры (мест может быть тысячи)."""
    sections = list(
        seat_map.sections.annotate(seats_count=Count("seats")).order_by("sort_order", "id")
    )
    return {
        "id": seat_map.pk,
        "venue_id": seat_map.venue_id,
        "version": seat_map.version,
        "frozen_at": seat_map.frozen_at,
        "total_seats": sum(section.seats_count for section in sections),
        "sections": [
            {
                "id": section.pk,
                "name": section.name,
                "kind": section.kind,
                "capacity": section.capacity,
                "seats_count": section.seats_count,
            }
            for section in sections
        ],
    }


def venue_in_organization(*, venue_id: int, organization_id: int) -> bool:
    from .models import Venue

    return Venue.objects.filter(pk=venue_id, organization_id=organization_id).exists()


def seat_map_in_venue(*, seat_map_id: int, venue_id: int) -> bool:
    from .models import SeatMap

    return SeatMap.objects.filter(pk=seat_map_id, venue_id=venue_id).exists()


def section_in_seat_map(*, section_id: int, seat_map_id: int) -> bool:
    from .models import Section

    return Section.objects.filter(pk=section_id, seat_map_id=seat_map_id).exists()


def venue_city(*, venue_id: int) -> str:
    from .models import Venue

    return Venue.objects.filter(pk=venue_id).values_list("city", flat=True).first() or ""


def seat_map_sections(*, seat_map_id: int) -> list[dict]:
    from django.db.models import Count, IntegerField, OuterRef, Subquery, Value
    from django.db.models.functions import Coalesce

    from .models import Seat, Section

    seats = (
        Seat.objects.filter(section=OuterRef("pk"))
        .order_by()
        .values("section")
        .annotate(c=Count("pk"))
        .values("c")
    )
    return list(
        Section.objects.filter(seat_map_id=seat_map_id)
        .annotate(seats_count=Coalesce(Subquery(seats, output_field=IntegerField()), Value(0)))
        .order_by("sort_order", "id")
        .values("id", "name", "kind", "capacity", "seats_count")
    )


def seat_section_map(*, seat_ids) -> dict[int, int]:
    """{seat_id: section_id} только для существующих мест из переданных."""
    from .models import Seat

    return dict(Seat.objects.filter(pk__in=list(seat_ids)).values_list("pk", "section_id"))
