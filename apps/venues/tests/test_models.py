import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.venues.models import Seat, SeatMap, Section, Venue, validate_timezone

pytestmark = pytest.mark.django_db


@pytest.fixture
def venue():
    Organization = apps.get_model("organizations", "Organization")
    org = Organization.objects.create(name="Орг", slug="org")
    return Venue.objects.create(
        organization=org, name="Зал", address="ул. Ленина 1", city="Бишкек", timezone="Asia/Bishkek"
    )


def test_seat_map_version_is_unique_per_venue(venue):
    SeatMap.objects.create(venue=venue, version=1)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            SeatMap.objects.create(venue=venue, version=1)
    SeatMap.objects.create(venue=venue, version=2)


def test_section_kind_and_capacity_must_agree(venue):
    seat_map = SeatMap.objects.create(venue=venue, version=1)
    bad = [
        {"kind": "standing", "capacity": None},
        {"kind": "standing", "capacity": 0},
        {"kind": "seated", "capacity": 100},
    ]
    for kwargs in bad:
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Section.objects.create(seat_map=seat_map, name="Х", **kwargs)
    Section.objects.create(seat_map=seat_map, name="Танцпол", kind="standing", capacity=300)
    Section.objects.create(seat_map=seat_map, name="Партер", kind="seated")


def test_seat_triple_is_unique(venue):
    seat_map = SeatMap.objects.create(venue=venue, version=1)
    section = Section.objects.create(seat_map=seat_map, name="Партер", kind="seated")
    Seat.objects.create(section=section, row="1", row_index=1, number=5)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Seat.objects.create(section=section, row="1", row_index=1, number=5)
    Seat.objects.create(section=section, row="1", row_index=1, number=6)


def test_timezone_validator():
    validate_timezone("Asia/Bishkek")
    for bad in ["Mars/Base", "../etc/passwd", "", "a\x00b"]:
        with pytest.raises(ValidationError):
            validate_timezone(bad)
