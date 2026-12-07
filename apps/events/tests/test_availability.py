from datetime import timedelta

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.events import services
from apps.events.models import Event
from apps.events.tests import providers
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db
FAKE = "apps.events.tests.providers.fake"


@pytest.fixture(autouse=True)
def _providers(settings):
    settings.EVENT_OCCUPANCY_PROVIDERS = [FAKE]
    providers.DATA.clear()
    yield
    providers.DATA.clear()


@pytest.fixture
def owner():
    return get_user_model().objects.create_user(email="o@example.com", password="Str0ng-pass-phrase-2026")


@pytest.fixture
def event(owner):
    org = org_services.organization_create(user=owner, name="Орг", slug="org")
    venue = venue_services.venue_create(
        actor=owner, organization_id=org.pk, name="З", address="а", city="Ош", timezone="Asia/Bishkek"
    )
    sections = [
        {"name": "Партер", "kind": "seated", "rows": [{"label": "1", "seats": 3}, {"label": "2", "seats": 3}]},
        {"name": "Танцпол", "kind": "standing", "capacity": 50},
    ]
    sm = venue_services.seat_map_create(actor=owner, venue_id=venue.pk, sections=sections)
    start = timezone.now() + timedelta(days=30)
    return services.event_create(
        actor=owner, organization_id=org.pk, venue_id=venue.pk, seat_map_id=sm.pk, title="К",
        category="c", starts_at=start, ends_at=start + timedelta(hours=1),
    )


def set_status(event, status):
    Event.objects.filter(pk=event.pk).update(status=status)


def section_id(event, name):
    return apps.get_model("venues", "Section").objects.get(seat_map_id=event.seat_map_id, name=name).pk


def seat_ids(event):
    seat = apps.get_model("venues", "Seat")
    return list(seat.objects.filter(section__seat_map_id=event.seat_map_id).order_by("id").values_list("id", flat=True))


def get(event_id, user=None):
    api = APIClient()
    if user:
        api.force_authenticate(user)
    return api.get(f"/api/v1/events/{event_id}/availability/")


def sections(response):
    return {s["name"]: s for s in response.json()["sections"]}


def test_everything_is_free_without_orders(event):
    set_status(event, "published")
    r = get(event.pk)
    assert r.status_code == 200
    assert set(r.json()) == {"event_id", "as_of", "sections"} and r.json()["event_id"] == event.pk
    s = sections(r)
    assert s["Партер"]["free"] == 6 and s["Партер"]["taken_seat_ids"] == []
    assert s["Танцпол"]["free"] == 50 and "taken_seat_ids" not in s["Танцпол"]


def test_occupancy_comes_from_providers(event):
    set_status(event, "published")
    ids = seat_ids(event)
    providers.DATA[event.pk] = {"seat_ids": [ids[1], ids[0]], "standing": {section_id(event, "Танцпол"): 20}}
    s = sections(get(event.pk))
    assert s["Партер"]["free"] == 4 and s["Партер"]["taken_seat_ids"] == sorted([ids[0], ids[1]])
    assert s["Танцпол"]["free"] == 30


def test_unknown_seats_are_ignored_and_free_never_negative(event):
    set_status(event, "published")
    providers.DATA[event.pk] = {"seat_ids": [999999999], "standing": {section_id(event, "Танцпол"): 500}}
    s = sections(get(event.pk))
    assert s["Партер"]["free"] == 6 and s["Партер"]["taken_seat_ids"] == []
    assert s["Танцпол"]["free"] == 0


def test_providers_are_combined(event, settings):
    set_status(event, "published")
    settings.EVENT_OCCUPANCY_PROVIDERS = [FAKE, FAKE]
    ids = seat_ids(event)
    providers.DATA[event.pk] = {"seat_ids": [ids[0]], "standing": {section_id(event, "Танцпол"): 10}}
    s = sections(get(event.pk))
    assert s["Партер"]["free"] == 5 and s["Танцпол"]["free"] == 30


def test_visibility_follows_event_status(owner, event):
    assert get(event.pk).status_code == 404
    assert get(event.pk, user=owner).status_code == 200
    for status in ("published", "finished", "cancelled"):
        set_status(event, status)
        assert get(event.pk).status_code == 200


@pytest.mark.parametrize("bad_id", ["999999", "abc", "99999999999999999999999", "0"])
def test_garbage_id_is_404(bad_id):
    assert get(bad_id).status_code == 404
