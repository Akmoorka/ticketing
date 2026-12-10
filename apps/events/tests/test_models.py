from datetime import timedelta
from decimal import Decimal

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.events.models import Event, TicketType
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db


@pytest.fixture
def base():
    user = get_user_model().objects.create_user(email="o@example.com", password="Str0ng-pass-phrase-2026")
    org = org_services.organization_create(user=user, name="Орг", slug="org")
    venue = venue_services.venue_create(
        actor=user, organization_id=org.pk, name="Зал", address="ул. 1", city="Бишкек", timezone="Asia/Bishkek"
    )
    seat_map = venue_services.seat_map_create(
        actor=user, venue_id=venue.pk, sections=[{"name": "Танцпол", "kind": "standing", "capacity": 50}]
    )
    return org, venue, seat_map


def make_event(base, **kw):
    org, venue, seat_map = base
    start = timezone.now() + timedelta(days=30)
    data = dict(
        organization=org, venue=venue, seat_map=seat_map, title="Концерт", category="concert",
        starts_at=start, ends_at=start + timedelta(hours=2),
    )
    data.update(kw)
    return Event.objects.create(**data)


def test_defaults(base):
    e = make_event(base)
    assert e.status == "draft" and e.version == 1 and e.faq == [] and e.published_at is None


def test_end_must_be_after_start(base):
    start = timezone.now()
    with pytest.raises(IntegrityError), transaction.atomic():
        make_event(base, starts_at=start, ends_at=start)


def test_ticket_type_price_not_negative(base):
    e = make_event(base)
    with pytest.raises(IntegrityError), transaction.atomic():
        TicketType.objects.create(event=e, name="VIP", price=Decimal("-1"))


def test_ticket_type_name_unique_per_event(base):
    e = make_event(base)
    TicketType.objects.create(event=e, name="VIP", price=Decimal("10.00"))
    with pytest.raises(IntegrityError), transaction.atomic():
        TicketType.objects.create(event=e, name="VIP", price=Decimal("20.00"))


def test_sales_window_must_be_valid(base):
    e = make_event(base)
    now = timezone.now()
    with pytest.raises(IntegrityError), transaction.atomic():
        TicketType.objects.create(event=e, name="A", price=1, sales_start=now, sales_end=now)
    TicketType.objects.create(event=e, name="B", price=1, sales_start=now)
    assert TicketType.objects.count() == 1


def test_event_sales_end_cannot_be_after_start(base):
    start = timezone.now() + timedelta(days=30)
    with pytest.raises(IntegrityError), transaction.atomic():
        make_event(
            base, starts_at=start, ends_at=start + timedelta(hours=2),
            sales_end=start + timedelta(hours=1),
        )


def test_event_sales_start_must_be_before_sales_end(base):
    now = timezone.now()
    with pytest.raises(IntegrityError), transaction.atomic():
        make_event(base, sales_start=now, sales_end=now)
    assert make_event(base, sales_start=now).currency == "KGS"
