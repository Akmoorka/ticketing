from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import F
from django.utils import timezone
from rest_framework.test import APIClient

from apps.events import services
from apps.events.models import Event
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db
URL = "/api/v1/events/"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture
def ctx():
    owner = get_user_model().objects.create_user(email="o@example.com", password="Str0ng-pass-phrase-2026")
    org = org_services.organization_create(user=owner, name="Орг", slug="org")
    return owner, org


def make(ctx, title, *, city="Ош", category="concert", prices=("100.00",), days=30, description="", publish=True):
    owner, org = ctx
    venue = venue_services.venue_create(
        actor=owner, organization_id=org.pk, name="З", address="а", city=city, timezone="Asia/Bishkek"
    )
    sm = venue_services.seat_map_create(
        actor=owner, venue_id=venue.pk, sections=[{"name": "Т", "kind": "standing", "capacity": 10}]
    )
    start = timezone.now() + timedelta(days=days)
    event = services.event_create(
        actor=owner, organization_id=org.pk, venue_id=venue.pk, seat_map_id=sm.pk, title=title,
        description=description, category=category, starts_at=start, ends_at=start + timedelta(hours=1),
    )
    for i, price in enumerate(prices):
        services.ticket_type_create(actor=owner, event_id=event.pk, name=f"T{i}", price=Decimal(price))
    if publish:
        Event.objects.filter(pk=event.pk).update(status="published", published_at=timezone.now())
    return event


def get(**params):
    return APIClient().get(URL, params)


def ids(response):
    return [card["id"] for card in response.json()["results"]]


def test_only_published_events_are_listed(ctx):
    a = make(ctx, "Опубликовано")
    make(ctx, "Черновик", publish=False)
    c = make(ctx, "На модерации", publish=False)
    Event.objects.filter(pk=c.pk).update(status="review")
    assert ids(get()) == [a.pk]


def test_card_shape_and_cheapest_price(ctx):
    make(ctx, "Концерт", prices=("300.00", "50.00"))
    card = get().json()["results"][0]
    assert set(card) == {"id", "title", "category", "city", "starts_at", "ends_at", "min_price"}
    assert card["min_price"] == "50.00"


def test_filters_and_search(ctx):
    a = make(ctx, "Рок концерт", city="Ош", category="concert", prices=("100",), days=10)
    b = make(ctx, "Выставка картин", city="Бишкек", category="expo", prices=("500",), days=40)
    assert ids(get(city="бишкек")) == [b.pk]
    assert ids(get(category="concert")) == [a.pk]
    assert ids(get(price_max="200")) == [a.pk]
    assert ids(get(q="концертов")) == [a.pk]
    assert ids(get(q="Выстовка")) == [b.pk]
    middle = (timezone.now() + timedelta(days=25)).date().isoformat()
    assert ids(get(date_from=middle)) == [b.pk]
    assert ids(get(date_to=middle)) == [a.pk]


def test_ordering(ctx):
    a = make(ctx, "Раньше", days=10)
    b = make(ctx, "Позже", days=40)
    assert ids(get()) == [a.pk, b.pk]
    assert ids(get(ordering="-starts_at")) == [b.pk, a.pk]
    assert len(ids(get(ordering="-published_at"))) == 2


def test_cursor_pagination_walks_everything_exactly_once(ctx):
    created = [make(ctx, f"Событие {i}", days=i + 1).pk for i in range(5)]
    r = APIClient().get(URL, {"limit": 2})
    seen, pages = [], 0
    while True:
        assert r.status_code == 200 and pages < 10
        seen += ids(r)
        pages += 1
        if not r.json()["next"]:
            break
        r = APIClient().get(r.json()["next"])
    assert seen == created and pages == 3


def test_card_cache_follows_version(ctx):
    e = make(ctx, "Старое")
    assert get().json()["results"][0]["title"] == "Старое"
    Event.objects.filter(pk=e.pk).update(title="Новое", version=F("version") + 1)
    assert get().json()["results"][0]["title"] == "Новое"


@pytest.mark.parametrize(
    "params",
    [
        {"ordering": "foo"}, {"price_max": "abc"}, {"price_max": "-1"},
        {"price_max": "1e400"}, {"price_max": "NaN"}, {"date_from": "вчера"}, {"date_to": "2026-13-45"},
        {"q": "a\x00b"}, {"q": "x" * 101}, {"city": "x" * 101}, {"category": "x" * 51},
    ],
)
def test_garbage_filters_are_400(ctx, params):
    make(ctx, "Концерт")
    assert get(**params).status_code == 400


@pytest.mark.parametrize(
    "params",
    [
        {"q": ""}, {"ordering": ""}, {"q": "'"}, {"q": "!!!:::"}, {"q": "%"}, {"q": "a" * 100}, {"q": "концерт & | ! ("},
        {"limit": "abc"}, {"limit": "-5"}, {"limit": "99999999999999999999"}, {"limit": "0"},
        {"date_to": "9999-12-31"}, {"date_from": "0001-01-01"}, {"unknown": "x"},
        {"city": "'; DROP TABLE events_event; --"},
    ],
)
def test_odd_but_harmless_params_are_200(ctx, params):
    make(ctx, "Концерт")
    assert get(**params).status_code == 200


def test_garbage_cursor_is_404_not_500(ctx):
    make(ctx, "Концерт")
    assert get(cursor="abc").status_code == 404
    assert get(cursor="a" * 3000).status_code in (400, 404)


def test_finish_task_closes_only_ended_published_events(ctx):
    from apps.events.tasks import finish_ended_events

    ended = make(ctx, "Прошло", days=1)
    live = make(ctx, "Будет", days=5)
    draft = make(ctx, "Черновик", days=1, publish=False)
    past = timezone.now() - timedelta(hours=1)
    Event.objects.filter(pk__in=[ended.pk, draft.pk]).update(
        starts_at=past - timedelta(hours=2), ends_at=past
    )
    assert finish_ended_events() == 1
    assert Event.objects.get(pk=ended.pk).status == "finished"
    assert Event.objects.get(pk=live.pk).status == "published"
    assert Event.objects.get(pk=draft.pk).status == "draft"
    assert finish_ended_events() == 0
    assert ids(get()) == [live.pk]


def test_available_filter_hides_sold_out_events(ctx):
    a = make(ctx, "Есть места")
    b = make(ctx, "Всё продано")
    services.event_set_sold_out(event_id=b.pk, sold_out=True)
    assert set(ids(get())) == {a.pk, b.pk}
    assert ids(get(available="true")) == [a.pk]
    services.event_set_sold_out(event_id=b.pk, sold_out=False)
    assert set(ids(get(available="true"))) == {a.pk, b.pk}


def test_available_garbage_is_400(ctx):
    make(ctx, "Концерт")
    assert get(available="maybe").status_code == 400
