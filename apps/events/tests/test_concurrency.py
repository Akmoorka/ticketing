import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils import timezone

from apps.events import services
from apps.events.exceptions import VersionMismatch
from apps.events.models import Event
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def owner():
    return get_user_model().objects.create_user(email="owner@example.com", password="Str0ng-pass-phrase-2026")


@pytest.fixture
def draft(owner):
    org = org_services.organization_create(user=owner, name="Орг", slug="org")
    venue = venue_services.venue_create(
        actor=owner, organization_id=org.pk, name="З", address="а", city="Ош", timezone="Asia/Bishkek"
    )
    sm = venue_services.seat_map_create(
        actor=owner, venue_id=venue.pk, sections=[{"name": "Т", "kind": "standing", "capacity": 10}]
    )
    start = timezone.now() + timedelta(days=30)
    return services.event_create(
        actor=owner, organization_id=org.pk, venue_id=venue.pk, seat_map_id=sm.pk,
        title="К", category="c", starts_at=start, ends_at=start + timedelta(hours=1),
    )


@pytest.mark.parametrize("attempt", range(10))
def test_two_updates_with_same_version_exactly_one_wins(owner, draft, attempt):
    barrier = threading.Barrier(2)

    def worker(title):
        try:
            barrier.wait(timeout=10)
            services.event_update(
                actor=owner, event_id=draft.pk, expected_version=1, changes={"title": title}
            )
            return "ok"
        except VersionMismatch:
            return "mismatch"
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(worker, ["A", "B"]))
    assert sorted(results) == ["mismatch", "ok"]
    event = Event.objects.get(pk=draft.pk)
    assert event.version == 2 and event.title in {"A", "B"}
