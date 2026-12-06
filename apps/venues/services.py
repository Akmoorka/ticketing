from django.db import transaction
from django.db.models import Max

from apps.organizations.selectors import membership_for

from .constants import MAX_SEATS_PER_MAP, MAX_SECTIONS_PER_MAP, SEAT_BATCH_SIZE
from .exceptions import InvalidSeatMap, RoleNotAllowed, VenueNotFound
from .models import Seat, SeatMap, Section, Venue

MANAGE_ROLES = {"owner", "manager"}


def _check_can_manage(actor, organization_id) -> None:
    membership = membership_for(actor, organization_id)
    if membership is None:
        raise VenueNotFound()
    if membership.role not in MANAGE_ROLES:
        raise RoleNotAllowed()


@transaction.atomic
def venue_create(*, actor, organization_id, name, address, city, timezone) -> Venue:
    _check_can_manage(actor, organization_id)
    return Venue.objects.create(
        organization_id=organization_id,
        name=name.strip(),
        address=address.strip(),
        city=city.strip(),
        timezone=timezone,
    )


def _validate_structure(sections: list) -> None:
    if not 1 <= len(sections) <= MAX_SECTIONS_PER_MAP:
        raise InvalidSeatMap(f"Секций должно быть от 1 до {MAX_SECTIONS_PER_MAP}.")
    names = [spec["name"] for spec in sections]
    if len(set(names)) != len(names):
        raise InvalidSeatMap("Названия секций должны быть уникальны.")
    total = 0
    for spec in sections:
        if spec["kind"] == Section.Kind.STANDING:
            if not spec.get("capacity"):
                raise InvalidSeatMap(f"У танцпола «{spec['name']}» не задана вместимость.")
            continue
        rows = spec.get("rows") or []
        if not rows:
            raise InvalidSeatMap(f"В секции «{spec['name']}» нет рядов.")
        labels = [row["label"] for row in rows]
        if len(set(labels)) != len(labels):
            raise InvalidSeatMap(f"В секции «{spec['name']}» повторяются ряды.")
        total += sum(row["seats"] for row in rows)
    if total > MAX_SEATS_PER_MAP:
        raise InvalidSeatMap(f"В схеме больше {MAX_SEATS_PER_MAP} мест.")


@transaction.atomic
def seat_map_create(*, actor, venue_id, sections: list) -> SeatMap:
    """Создать новую версию схемы одним запросом; места вставляются пачками."""
    venue = Venue.objects.filter(pk=venue_id).first()
    if venue is None:
        raise VenueNotFound()
    _check_can_manage(actor, venue.organization_id)
    _validate_structure(sections)
    venue = Venue.objects.select_for_update().get(pk=venue.pk)  # версии выдаём по очереди
    last = venue.seat_maps.aggregate(last=Max("version"))["last"] or 0
    seat_map = SeatMap.objects.create(venue=venue, version=last + 1)
    seats = []
    for order, spec in enumerate(sections):
        if spec["kind"] == Section.Kind.STANDING:
            Section.objects.create(
                seat_map=seat_map,
                name=spec["name"],
                kind=Section.Kind.STANDING,
                capacity=spec["capacity"],
                sort_order=order,
            )
            continue
        section = Section.objects.create(
            seat_map=seat_map, name=spec["name"], kind=Section.Kind.SEATED, sort_order=order
        )
        for row_index, row in enumerate(spec["rows"], start=1):
            seats.extend(
                Seat(section=section, row=row["label"], row_index=row_index, number=number)
                for number in range(1, row["seats"] + 1)
            )
    Seat.objects.bulk_create(seats, batch_size=SEAT_BATCH_SIZE)
    return seat_map


def seat_map_freeze(*, seat_map_id: int) -> None:
    """Замораживает схему при первой публикации мероприятия; повторный вызов ничего не меняет."""
    from django.utils import timezone

    from .models import SeatMap

    SeatMap.objects.filter(pk=seat_map_id, frozen_at__isnull=True).update(frozen_at=timezone.now())
