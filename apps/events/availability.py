from collections import defaultdict
from importlib import import_module

from django.conf import settings
from django.utils import timezone

from apps.venues import selectors as venue_selectors


def _occupancy(event_id):
    """Складываем занятость от всех поставщиков из настроек (занятые места и счётчики танцпола)."""
    taken_seats, standing = set(), defaultdict(int)
    for path in settings.EVENT_OCCUPANCY_PROVIDERS:
        module_name, func_name = path.rsplit(".", 1)
        data = getattr(import_module(module_name), func_name)(event_id) or {}
        taken_seats |= set(data.get("seat_ids", ()))
        for section_id, count in data.get("standing", {}).items():
            standing[section_id] += count
    return taken_seats, standing


def event_availability(event) -> dict:
    taken_seats, standing = _occupancy(event.pk)
    owner_of = venue_selectors.seat_section_map(seat_ids=taken_seats) if taken_seats else {}
    taken_by_section = defaultdict(list)
    for seat_id, section_id in owner_of.items():
        taken_by_section[section_id].append(seat_id)
    sections = []
    for section in venue_selectors.seat_map_sections(seat_map_id=event.seat_map_id):
        item = {"id": section["id"], "name": section["name"], "kind": section["kind"]}
        if section["kind"] == "standing":
            item["free"] = max(section["capacity"] - standing.get(section["id"], 0), 0)
        else:
            taken = sorted(taken_by_section.get(section["id"], []))
            item["free"] = section["seats_count"] - len(taken)
            item["taken_seat_ids"] = taken
        sections.append(item)
    return {"event_id": event.pk, "as_of": timezone.now(), "sections": sections}
