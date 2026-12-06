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
