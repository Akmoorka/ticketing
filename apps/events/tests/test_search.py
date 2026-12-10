from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db import connection
from django.utils import timezone

from apps.events import services
from apps.events.models import Event
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    owner = get_user_model().objects.create_user(email="o@example.com", password="Str0ng-pass-phrase-2026")
    org = org_services.organization_create(user=owner, name="Орг", slug="org")
    venue = venue_services.venue_create(
        actor=owner, organization_id=org.pk, name="З", address="а", city="Ош", timezone="Asia/Bishkek"
    )
    sm = venue_services.seat_map_create(
        actor=owner, venue_id=venue.pk, sections=[{"name": "Т", "kind": "standing", "capacity": 10}]
    )
    return owner, org, venue, sm


def make(ctx, title, description=""):
    owner, org, venue, sm = ctx
    start = timezone.now() + timedelta(days=30)
    return services.event_create(
        actor=owner, organization_id=org.pk, venue_id=venue.pk, seat_map_id=sm.pk,
        title=title, description=description, category="c",
        starts_at=start, ends_at=start + timedelta(hours=1),
    )


def fts(query):
    vector = SearchVector("title", "description", config="russian")
    return Event.objects.annotate(search=vector).filter(search=SearchQuery(query, config="russian"))


def test_city_is_copied_from_venue(ctx):
    assert make(ctx, "Концерт").city == "Ош"


def test_fts_uses_russian_stemming_in_title_and_description(ctx):
    a = make(ctx, "Рок концерт")
    b = make(ctx, "Выставка", "Лучшие концерты города")
    make(ctx, "Театр")
    assert {e.pk for e in fts("концертов")} == {a.pk, b.pk}


def test_fts_garbage_query_does_not_crash(ctx):
    make(ctx, "Концерт")
    for q in ["", "   ", "'", "!!!:::", "a" * 5000, "\\", "концерт & | ! ("]:
        list(fts(q))


def test_fts_query_uses_gin_index(ctx):
    make(ctx, "Концерт")
    with connection.cursor() as cur:
        cur.execute("SET LOCAL enable_seqscan = off")
    assert "event_fts_gin" in fts("концерт").explain()


def test_trigram_finds_typo_and_uses_index(ctx):
    e = make(ctx, "Концерт")
    make(ctx, "Театр")
    assert [x.pk for x in Event.objects.filter(title__trigram_similar="Концрт")] == [e.pk]
    with connection.cursor() as cur:
        cur.execute("SET LOCAL enable_seqscan = off")
    assert "event_title_trgm_gin" in Event.objects.filter(title__trigram_similar="Концрт").explain()
