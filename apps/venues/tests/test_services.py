import pytest
from django.apps import apps
from django.contrib.auth import get_user_model

from apps.organizations import services as org_services
from apps.venues import selectors, services
from apps.venues.exceptions import InvalidSeatMap, RoleNotAllowed, VenueNotFound
from apps.venues.models import Seat, SeatMap, Section

pytestmark = pytest.mark.django_db
PASSWORD = "Str0ng-pass-phrase-2026"

SECTIONS = [
    {
        "name": "Партер",
        "kind": "seated",
        "rows": [{"label": "1", "seats": 3}, {"label": "2", "seats": 3}],
    },
    {"name": "Танцпол", "kind": "standing", "capacity": 100},
]


def make_user(email):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


@pytest.fixture
def owner():
    return make_user("owner@example.com")


@pytest.fixture
def org(owner):
    return org_services.organization_create(user=owner, name="Орг", slug="org")


def add_member(org, email, role):
    user = make_user(email)
    apps.get_model("organizations", "Membership").objects.create(
        user=user, organization=org, role=role
    )
    return user


def make_venue(actor, org):
    return services.venue_create(
        actor=actor,
        organization_id=org.pk,
        name="Зал",
        address="ул. Ленина 1",
        city="Бишкек",
        timezone="Asia/Bishkek",
    )


def test_owner_and_manager_create_venue_checker_and_outsider_cannot(owner, org):
    manager = add_member(org, "m@example.com", "manager")
    checker = add_member(org, "c@example.com", "checker")
    outsider = make_user("o@example.com")
    make_venue(owner, org)
    make_venue(manager, org)
    with pytest.raises(RoleNotAllowed):
        make_venue(checker, org)
    with pytest.raises(VenueNotFound):
        make_venue(outsider, org)


def test_seat_map_layout_rows_numbers_and_standing_capacity(owner, org):
    venue = make_venue(owner, org)
    seat_map = services.seat_map_create(actor=owner, venue_id=venue.pk, sections=SECTIONS)
    seats = Seat.objects.filter(section__name="Партер").order_by("row_index", "number")
    assert list(seats.values_list("row", "row_index", "number")) == [
        ("1", 1, 1), ("1", 1, 2), ("1", 1, 3), ("2", 2, 1), ("2", 2, 2), ("2", 2, 3),
    ]
    standing = Section.objects.get(seat_map=seat_map, name="Танцпол")
    assert standing.capacity == 100 and not standing.seats.exists()
    summary = selectors.seat_map_summary(seat_map)
    assert summary["total_seats"] == 6 and summary["version"] == 1
    assert [s["name"] for s in summary["sections"]] == ["Партер", "Танцпол"]


def test_each_new_seat_map_gets_next_version_and_old_one_stays(owner, org):
    venue = make_venue(owner, org)
    first = services.seat_map_create(actor=owner, venue_id=venue.pk, sections=SECTIONS)
    second = services.seat_map_create(actor=owner, venue_id=venue.pk, sections=SECTIONS)
    assert (first.version, second.version) == (1, 2)
    assert Seat.objects.filter(section__seat_map=first).count() == 6


def test_seat_map_permissions(owner, org):
    venue = make_venue(owner, org)
    checker = add_member(org, "c@example.com", "checker")
    outsider = make_user("o@example.com")
    with pytest.raises(RoleNotAllowed):
        services.seat_map_create(actor=checker, venue_id=venue.pk, sections=SECTIONS)
    with pytest.raises(VenueNotFound):
        services.seat_map_create(actor=outsider, venue_id=venue.pk, sections=SECTIONS)
    with pytest.raises(VenueNotFound):
        services.seat_map_create(actor=owner, venue_id=999999, sections=SECTIONS)
    assert SeatMap.objects.count() == 0


def rows(count, seats):
    return [{"label": str(i), "seats": seats} for i in range(1, count + 1)]


BAD_MAPS = {
    "duplicate_sections": [
        {"name": "A", "kind": "standing", "capacity": 1},
        {"name": "A", "kind": "standing", "capacity": 1},
    ],
    "duplicate_rows": [
        {"name": "A", "kind": "seated", "rows": [{"label": "1", "seats": 2}] * 2}
    ],
    "too_many_sections": [
        {"name": f"S{i}", "kind": "standing", "capacity": 1} for i in range(51)
    ],
    "too_many_seats": [
        {"name": "A", "kind": "seated", "rows": rows(10, 500) + [{"label": "x", "seats": 1}]}
    ],
    "seated_without_rows": [{"name": "A", "kind": "seated", "rows": []}],
    "standing_without_capacity": [{"name": "A", "kind": "standing"}],
    "no_sections": [],
}


@pytest.mark.parametrize("sections", list(BAD_MAPS.values()), ids=list(BAD_MAPS))
def test_invalid_maps_are_rejected_and_nothing_is_created(owner, org, sections):
    venue = make_venue(owner, org)
    with pytest.raises(InvalidSeatMap):
        services.seat_map_create(actor=owner, venue_id=venue.pk, sections=sections)
    assert SeatMap.objects.count() == 0


def test_five_thousand_seats_are_inserted_in_batches(owner, org, django_assert_max_num_queries):
    venue = make_venue(owner, org)
    sections = [{"name": "Весь зал", "kind": "seated", "rows": rows(10, 500)}]
    with django_assert_max_num_queries(25):
        seat_map = services.seat_map_create(actor=owner, venue_id=venue.pk, sections=sections)
    assert Seat.objects.filter(section__seat_map=seat_map).count() == 5000
