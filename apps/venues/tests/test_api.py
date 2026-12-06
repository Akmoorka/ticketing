import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.organizations import services as org_services
from apps.venues.models import SeatMap, Venue

pytestmark = pytest.mark.django_db
PASSWORD = "Str0ng-pass-phrase-2026"

VENUE = {"name": "Зал", "address": "ул. Ленина 1", "city": "Бишкек", "timezone": "Asia/Bishkek"}
SECTIONS = [
    {"name": "Партер", "kind": "seated", "rows": [{"label": "1", "seats": 3}, {"label": "2", "seats": 3}]},
    {"name": "Танцпол", "kind": "standing", "capacity": 100},
]


def make_user(email):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def venues_url(org_id):
    return f"/api/v1/organizations/{org_id}/venues/"


def maps_url(venue_id):
    return f"/api/v1/venues/{venue_id}/seat-maps/"


@pytest.fixture
def owner():
    return make_user("owner@example.com")


@pytest.fixture
def org(owner):
    return org_services.organization_create(user=owner, name="Орг", slug="org")


@pytest.fixture
def venue(owner, org):
    return Venue.objects.create(organization=org, **VENUE)


def add_member(org, email, role):
    user = make_user(email)
    apps.get_model("organizations", "Membership").objects.create(
        user=user, organization=org, role=role
    )
    return user


def test_owner_creates_venue(owner, org):
    r = client_for(owner).post(venues_url(org.pk), VENUE, format="json")
    assert r.status_code == 201
    assert set(r.json()) == {"id", "organization_id", "name", "address", "city", "timezone"}


def test_venue_roles_manager_ok_checker_403_outsider_404_anonymous_401(org):
    manager = add_member(org, "m@example.com", "manager")
    checker = add_member(org, "c@example.com", "checker")
    outsider = make_user("o@example.com")
    assert client_for(manager).post(venues_url(org.pk), VENUE, format="json").status_code == 201
    assert client_for(checker).post(venues_url(org.pk), VENUE, format="json").status_code == 403
    assert client_for(outsider).post(venues_url(org.pk), VENUE, format="json").status_code == 404
    assert APIClient().post(venues_url(org.pk), VENUE, format="json").status_code == 401


def test_extra_fields_cannot_move_venue_to_another_organization(owner, org):
    body = {**VENUE, "organization_id": 999, "organization": 999}
    r = client_for(owner).post(venues_url(org.pk), body, format="json")
    assert r.status_code == 201 and r.json()["organization_id"] == org.pk


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {**VENUE, "timezone": "Mars/Base"},
        {**VENUE, "timezone": "../etc/passwd"},
        {**VENUE, "name": ""},
        {**VENUE, "name": "x" * 500},
        {**VENUE, "city": None},
        {**VENUE, "city": ["a"]},
        {**VENUE, "address": "a\x00b"},
    ],
)
def test_venue_garbage_is_400(owner, org, payload):
    r = client_for(owner).post(venues_url(org.pk), payload, format="json")
    assert r.status_code == 400 and Venue.objects.count() == 0


@pytest.mark.parametrize("org_id", ["abc", "99999999999999999999999", "-1", "0"])
def test_venue_garbage_org_id_is_404(owner, org_id):
    assert client_for(owner).post(venues_url(org_id), VENUE, format="json").status_code == 404


def test_seat_map_summary_and_versions(owner, venue):
    api = client_for(owner)
    first = api.post(maps_url(venue.pk), {"sections": SECTIONS}, format="json")
    assert first.status_code == 201
    body = first.json()
    assert body["version"] == 1 and body["total_seats"] == 6 and body["frozen_at"] is None
    assert [s["name"] for s in body["sections"]] == ["Партер", "Танцпол"]
    assert api.post(maps_url(venue.pk), {"sections": SECTIONS}, format="json").json()["version"] == 2


def test_seat_map_roles(org, venue):
    checker = add_member(org, "c@example.com", "checker")
    outsider = make_user("o@example.com")
    body = {"sections": SECTIONS}
    assert client_for(checker).post(maps_url(venue.pk), body, format="json").status_code == 403
    assert client_for(outsider).post(maps_url(venue.pk), body, format="json").status_code == 404
    assert APIClient().post(maps_url(venue.pk), body, format="json").status_code == 401
    assert SeatMap.objects.count() == 0


def test_server_controls_version_and_freezing(owner, venue):
    body = {"sections": SECTIONS, "version": 99, "frozen_at": "2020-01-01T00:00:00Z"}
    r = client_for(owner).post(maps_url(venue.pk), body, format="json")
    assert r.status_code == 201 and r.json()["version"] == 1 and r.json()["frozen_at"] is None


def standing(name="A", capacity=10, **extra):
    return {"name": name, "kind": "standing", "capacity": capacity, **extra}


def seated(name="A", rows=None, **extra):
    rows = [{"label": "1", "seats": 5}] if rows is None else rows
    return {"name": name, "kind": "seated", "rows": rows, **extra}


BAD_MAPS = [
    {},
    {"sections": []},
    {"sections": "x"},
    {"sections": [1]},
    {"sections": [{}]},
    {"sections": [seated(rows=[])]},
    {"sections": [{"name": "A", "kind": "seated"}]},
    {"sections": [seated(rows=[{"label": "1", "seats": 0}])]},
    {"sections": [seated(rows=[{"label": "1", "seats": 10**9}])]},
    {"sections": [seated(rows=[{"label": "x" * 11, "seats": 5}])]},
    {"sections": [seated(capacity=5)]},
    {"sections": [{"name": "A", "kind": "standing"}]},
    {"sections": [standing(capacity=0)]},
    {"sections": [standing(capacity=10**12)]},
    {"sections": [standing(rows=[{"label": "1", "seats": 1}])]},
    {"sections": [standing(name="A\x00")]},
    {"sections": [{"name": "A", "kind": "circus", "capacity": 10}]},
    {"sections": [standing("A"), standing("A")]},
    {"sections": [seated(rows=[{"label": "1", "seats": 2}, {"label": "1", "seats": 2}])]},
    {"sections": [seated(rows=[{"label": str(i), "seats": 500} for i in range(1, 12)])]},
    {"sections": [standing(f"S{i}") for i in range(51)]},
]


@pytest.mark.parametrize("payload", BAD_MAPS)
def test_seat_map_garbage_is_400_and_nothing_is_created(owner, venue, payload):
    r = client_for(owner).post(maps_url(venue.pk), payload, format="json")
    assert r.status_code == 400 and SeatMap.objects.count() == 0


def test_body_that_is_not_an_object_is_400(owner, venue):
    api = client_for(owner)
    assert api.post(maps_url(venue.pk), [1, 2], format="json").status_code == 400
    assert api.post(maps_url(venue.pk), "[1, 2", content_type="application/json").status_code == 400


@pytest.mark.parametrize("venue_id", ["abc", "99999999999999999999999", "0"])
def test_seat_map_garbage_venue_id_is_404(owner, venue_id):
    r = client_for(owner).post(maps_url(venue_id), {"sections": SECTIONS}, format="json")
    assert r.status_code == 404
