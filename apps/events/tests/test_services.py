from datetime import timedelta
from decimal import Decimal

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.events import services
from apps.events.exceptions import EventNotEditable, EventNotFound, InvalidEvent, RoleNotAllowed
from apps.events.models import Event
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db
PW = "Str0ng-pass-phrase-2026"
SECTIONS = [
    {"name": "Партер", "kind": "seated", "rows": [{"label": "1", "seats": 3}]},
    {"name": "Танцпол", "kind": "standing", "capacity": 50},
]


def user(email):
    return get_user_model().objects.create_user(email=email, password=PW)


def add_member(org, email, role):
    u = user(email)
    apps.get_model("organizations", "Membership").objects.create(user=u, organization=org, role=role)
    return u


@pytest.fixture
def owner():
    return user("owner@example.com")


@pytest.fixture
def ctx(owner):
    org = org_services.organization_create(user=owner, name="Орг", slug="org")
    venue = venue_services.venue_create(
        actor=owner, organization_id=org.pk, name="Зал", address="ул. 1", city="Бишкек", timezone="Asia/Bishkek"
    )
    seat_map = venue_services.seat_map_create(actor=owner, venue_id=venue.pk, sections=SECTIONS)
    return org, venue, seat_map


def create(actor, ctx, **kw):
    org, venue, seat_map = ctx
    start = timezone.now() + timedelta(days=30)
    data = dict(
        actor=actor, organization_id=org.pk, venue_id=venue.pk, seat_map_id=seat_map.pk,
        title="Концерт", category="concert", starts_at=start, ends_at=start + timedelta(hours=2),
    )
    data.update(kw)
    return services.event_create(**data)


def section_id(seat_map, name):
    return apps.get_model("venues", "Section").objects.get(seat_map_id=seat_map.pk, name=name).pk


def test_owner_creates_draft_and_audit_written(owner, ctx):
    e = create(owner, ctx)
    assert e.status == "draft" and e.version == 1
    audit = apps.get_model("audit", "AuditEntry").objects.filter(action="event.created")
    assert audit.count() == 1 and audit.first().organization_id == ctx[0].pk


def test_manager_ok_checker_forbidden_outsider_not_found(owner, ctx):
    org = ctx[0]
    assert create(add_member(org, "m@example.com", "manager"), ctx)
    with pytest.raises(RoleNotAllowed):
        create(add_member(org, "c@example.com", "checker"), ctx)
    with pytest.raises(EventNotFound):
        create(user("x@example.com"), ctx)
    assert Event.objects.count() == 1


def test_venue_from_another_organization_rejected(owner, ctx):
    other_org = org_services.organization_create(user=owner, name="Другая", slug="other")
    other_venue = venue_services.venue_create(
        actor=owner, organization_id=other_org.pk, name="Чужой", address="a", city="Ош", timezone="Asia/Bishkek"
    )
    with pytest.raises(InvalidEvent):
        create(owner, ctx, venue_id=other_venue.pk)


def test_seat_map_from_another_venue_rejected(owner, ctx):
    org, _, _ = ctx
    venue2 = venue_services.venue_create(
        actor=owner, organization_id=org.pk, name="Второй", address="a", city="Ош", timezone="Asia/Bishkek"
    )
    map2 = venue_services.seat_map_create(actor=owner, venue_id=venue2.pk, sections=SECTIONS)
    with pytest.raises(InvalidEvent):
        create(owner, ctx, seat_map_id=map2.pk)


def test_end_before_start_rejected(owner, ctx):
    now = timezone.now()
    with pytest.raises(InvalidEvent):
        create(owner, ctx, starts_at=now, ends_at=now - timedelta(hours=1))


def test_ticket_type_created_for_section_of_event_map(owner, ctx):
    e = create(owner, ctx)
    tt = services.ticket_type_create(
        actor=owner, event_id=e.pk, name="Партер", price=Decimal("500.00"),
        section_id=section_id(ctx[2], "Партер"), quantity_limit=2,
    )
    assert tt.price == Decimal("500.00") and tt.event_id == e.pk


def test_ticket_type_foreign_section_rejected(owner, ctx):
    org, venue, _ = ctx
    map2 = venue_services.seat_map_create(actor=owner, venue_id=venue.pk, sections=SECTIONS)
    e = create(owner, ctx)
    with pytest.raises(InvalidEvent):
        services.ticket_type_create(actor=owner, event_id=e.pk, name="A", price=1, section_id=section_id(map2, "Партер"))


def test_ticket_type_bad_values_rejected(owner, ctx):
    e = create(owner, ctx)
    now = timezone.now()
    with pytest.raises(InvalidEvent):
        services.ticket_type_create(actor=owner, event_id=e.pk, name="A", price=-1)
    with pytest.raises(InvalidEvent):
        services.ticket_type_create(actor=owner, event_id=e.pk, name="A", price=1, sales_start=now, sales_end=now)
    services.ticket_type_create(actor=owner, event_id=e.pk, name="A", price=1)
    with pytest.raises(InvalidEvent):
        services.ticket_type_create(actor=owner, event_id=e.pk, name="A", price=2)


def test_ticket_type_roles_and_non_draft(owner, ctx):
    e = create(owner, ctx)
    with pytest.raises(RoleNotAllowed):
        services.ticket_type_create(actor=add_member(ctx[0], "c@example.com", "checker"), event_id=e.pk, name="A", price=1)
    with pytest.raises(EventNotFound):
        services.ticket_type_create(actor=user("x@example.com"), event_id=e.pk, name="A", price=1)
    with pytest.raises(EventNotFound):
        services.ticket_type_create(actor=owner, event_id=999999, name="A", price=1)
    Event.objects.filter(pk=e.pk).update(status="published")
    with pytest.raises(EventNotEditable):
        services.ticket_type_create(actor=owner, event_id=e.pk, name="B", price=1)
