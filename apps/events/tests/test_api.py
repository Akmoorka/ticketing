from datetime import timedelta

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.events.models import Event
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db
PW = "Str0ng-pass-phrase-2026"


def make_user(email, staff=False):
    u = get_user_model().objects.create_user(email=email, password=PW)
    if staff:
        u.is_staff = True
        u.save()
    return u


def client_for(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def events_url(org_id):
    return f"/api/v1/organizations/{org_id}/events/"


def action_url(event_id, name):
    return f"/api/v1/events/{event_id}/{name}/"


def moderation_url(event_id, name):
    return f"/api/v1/moderation/events/{event_id}/{name}/"


@pytest.fixture
def owner():
    return make_user("owner@example.com")


@pytest.fixture
def moderator():
    return make_user("mod@example.com", staff=True)


@pytest.fixture
def ctx(owner):
    org = org_services.organization_create(user=owner, name="Орг", slug="org")
    venue = venue_services.venue_create(
        actor=owner, organization_id=org.pk, name="З", address="а", city="Ош", timezone="Asia/Bishkek"
    )
    sm = venue_services.seat_map_create(
        actor=owner, venue_id=venue.pk, sections=[{"name": "Т", "kind": "standing", "capacity": 10}]
    )
    return org, venue, sm


@pytest.fixture
def payload(ctx):
    _, venue, sm = ctx
    start = timezone.now() + timedelta(days=30)
    return {
        "venue_id": venue.pk, "seat_map_id": sm.pk, "title": "Концерт", "category": "concert",
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat(),
        "description": "Описание", "faq": [{"question": "Вход?", "answer": "С 18:00"}],
    }


@pytest.fixture
def event_id(owner, ctx, payload):
    r = client_for(owner).post(events_url(ctx[0].pk), payload, format="json")
    assert r.status_code == 201
    return r.json()["id"]


def approve_org(org):
    apps.get_model("organizations", "Organization").objects.filter(pk=org.pk).update(status="approved")


def test_create_event_response_and_defaults(owner, ctx, payload):
    r = client_for(owner).post(events_url(ctx[0].pk), payload, format="json")
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "draft" and body["version"] == 1 and body["faq"][0]["question"] == "Вход?"
    assert set(body) == {
        "id", "organization_id", "venue_id", "seat_map_id", "title", "description", "category",
        "starts_at", "ends_at", "faq", "status", "moderation_comment", "version",
        "currency", "sales_start", "sales_end", "high_demand",
    }


def test_client_cannot_set_status_or_version(owner, ctx, payload):
    r = client_for(owner).post(
        events_url(ctx[0].pk), {**payload, "status": "published", "version": 99}, format="json"
    )
    assert r.status_code == 201 and r.json()["status"] == "draft" and r.json()["version"] == 1


def test_roles_on_create(ctx, payload):
    org = ctx[0]
    checker = make_user("c@example.com")
    apps.get_model("organizations", "Membership").objects.create(user=checker, organization=org, role="checker")
    outsider = make_user("x@example.com")
    assert client_for(checker).post(events_url(org.pk), payload, format="json").status_code == 403
    assert client_for(outsider).post(events_url(org.pk), payload, format="json").status_code == 404
    assert APIClient().post(events_url(org.pk), payload, format="json").status_code == 401
    assert Event.objects.count() == 0


def test_full_flow_to_published(owner, moderator, ctx, event_id):
    api = client_for(owner)
    assert api.post(action_url(event_id, "submit"), format="json").status_code == 400
    tt = api.post(action_url(event_id, "ticket-types"), {"name": "Входной", "price": "500.00"}, format="json")
    assert tt.status_code == 201 and tt.json()["price"] == "500.00"
    r = api.post(action_url(event_id, "submit"), format="json")
    assert r.status_code == 409 and r.json()["code"] == "organization_not_approved"
    approve_org(ctx[0])
    assert api.post(action_url(event_id, "submit"), format="json").json()["status"] == "review"
    mod = client_for(moderator)
    r = mod.post(moderation_url(event_id, "approve"), format="json")
    assert r.status_code == 200 and r.json()["status"] == "published"
    r = api.post(action_url(event_id, "ticket-types"), {"name": "Ещё", "price": "1"}, format="json")
    assert r.status_code == 409 and r.json()["code"] == "event_not_editable"
    assert mod.post(moderation_url(event_id, "approve"), format="json").status_code == 409


def test_reject_flow(owner, moderator, ctx, event_id):
    approve_org(ctx[0])
    api = client_for(owner)
    api.post(action_url(event_id, "ticket-types"), {"name": "A", "price": "1"}, format="json")
    api.post(action_url(event_id, "submit"), format="json")
    mod = client_for(moderator)
    assert mod.post(moderation_url(event_id, "reject"), {"comment": "  "}, format="json").status_code == 400
    r = mod.post(moderation_url(event_id, "reject"), {"comment": "Нет афиши"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "draft" and r.json()["moderation_comment"] == "Нет афиши"


def test_organizer_cannot_moderate(owner, event_id):
    api = client_for(owner)
    assert api.post(moderation_url(event_id, "approve"), format="json").status_code == 403
    assert api.post(moderation_url(event_id, "reject"), {"comment": "x"}, format="json").status_code == 403


def test_foreign_organizer_gets_404_everywhere(event_id):
    stranger = client_for(make_user("s@example.com"))
    assert stranger.post(action_url(event_id, "submit"), format="json").status_code == 404
    r = stranger.post(action_url(event_id, "ticket-types"), {"name": "A", "price": "1"}, format="json")
    assert r.status_code == 404


def bad(payload, **over):
    return {**payload, **over}


@pytest.mark.parametrize(
    "over",
    [
        {"title": ""}, {"title": "x" * 500}, {"title": None}, {"title": ["a"]}, {"title": "a\x00b"},
        {"category": ""}, {"category": {"a": 1}},
        {"starts_at": "вчера"}, {"starts_at": None}, {"ends_at": "2026-13-45"},
        {"venue_id": "abc"}, {"venue_id": 0}, {"venue_id": -5}, {"venue_id": 10**30},
        {"seat_map_id": 10**30}, {"seat_map_id": 999999}, {"venue_id": 999999},
        {"faq": "x"}, {"faq": [1]}, {"faq": [{"question": "q"}]},
        {"faq": [{"question": "q", "answer": "a"}] * 21},
        {"description": "x" * 6000},
    ],
)
def test_create_garbage_is_400(owner, ctx, payload, over):
    r = client_for(owner).post(events_url(ctx[0].pk), bad(payload, **over), format="json")
    assert r.status_code == 400 and Event.objects.count() == 0


def test_end_before_start_is_400(owner, ctx, payload):
    r = client_for(owner).post(
        events_url(ctx[0].pk), bad(payload, ends_at=payload["starts_at"]), format="json"
    )
    assert r.status_code == 400


def test_body_not_an_object_is_400(owner, ctx):
    api = client_for(owner)
    assert api.post(events_url(ctx[0].pk), [1], format="json").status_code == 400
    assert api.post(events_url(ctx[0].pk), "{oops", content_type="application/json").status_code == 400


@pytest.mark.parametrize(
    "body",
    [
        {}, {"name": "A"}, {"price": "1"}, {"name": "", "price": "1"}, {"name": "A", "price": "-1"},
        {"name": "A", "price": "abc"}, {"name": "A", "price": "1e400"}, {"name": "A", "price": "NaN"},
        {"name": "A", "price": "123456789012.00"}, {"name": "A", "price": "1.234"},
        {"name": "A", "price": "1", "quantity_limit": 0}, {"name": "A", "price": "1", "quantity_limit": 10**12},
        {"name": "A", "price": "1", "section_id": 10**30}, {"name": "A", "price": "1", "section_id": 999999},
        {"name": "A", "price": "1", "sales_start": "x"},
        {"name": "A", "price": "1", "sales_start": "2026-01-02T00:00:00Z", "sales_end": "2026-01-01T00:00:00Z"},
    ],
)
def test_ticket_type_garbage_is_400(owner, event_id, body):
    r = client_for(owner).post(action_url(event_id, "ticket-types"), body, format="json")
    assert r.status_code == 400


@pytest.mark.parametrize("bad_id", ["abc", "99999999999999999999999", "0"])
def test_garbage_event_id_is_404(owner, bad_id):
    api = client_for(owner)
    assert api.post(action_url(bad_id, "submit"), format="json").status_code == 404
    assert api.post(action_url(bad_id, "ticket-types"), {"name": "A", "price": "1"}, format="json").status_code == 404


def event_url(event_id):
    return f"/api/v1/events/{event_id}/"


def patch(api, event_id, body, etag='"1"'):
    extra = {} if etag is None else {"HTTP_IF_MATCH": etag}
    return api.patch(event_url(event_id), body, format="json", **extra)


def set_status(event_id, status):
    Event.objects.filter(pk=event_id).update(status=status)


def test_get_draft_visibility_and_etag(owner, moderator, event_id):
    r = client_for(owner).get(event_url(event_id))
    assert r.status_code == 200 and r["ETag"] == '"1"' and r.json()["ticket_types"] == []
    assert client_for(moderator).get(event_url(event_id)).status_code == 200
    assert APIClient().get(event_url(event_id)).status_code == 404
    assert client_for(make_user("x@example.com")).get(event_url(event_id)).status_code == 404


def test_get_published_is_public(event_id):
    set_status(event_id, "published")
    assert APIClient().get(event_url(event_id)).status_code == 200


@pytest.mark.parametrize("bad_id", ["abc", "99999999999999999999999", "0"])
def test_get_garbage_id_is_404(bad_id):
    assert APIClient().get(event_url(bad_id)).status_code == 404


def test_patch_without_if_match_is_428(owner, event_id):
    r = patch(client_for(owner), event_id, {"title": "Новое"}, etag=None)
    assert r.status_code == 428 and r.json()["code"] == "precondition_required"


@pytest.mark.parametrize("etag", ["abc", "*", '"1"; DROP', "-1", "12345678901", ""])
def test_patch_garbage_if_match_is_400(owner, event_id, etag):
    assert patch(client_for(owner), event_id, {"title": "Новое"}, etag=etag).status_code == 400


def test_patch_stale_version_is_412(owner, event_id):
    api = client_for(owner)
    r = patch(api, event_id, {"title": "Новое"}, etag='"7"')
    assert r.status_code == 412 and r.json()["code"] == "precondition_failed"
    assert patch(api, event_id, {"title": "Новое"}, etag="9999999999").status_code == 412
    assert Event.objects.get(pk=event_id).title == "Концерт"


def test_patch_ok_bumps_version_and_old_etag_dies(owner, event_id):
    api = client_for(owner)
    r = patch(api, event_id, {"title": "Новое"})
    assert r.status_code == 200 and r["ETag"] == '"2"' and r.json()["version"] == 2
    assert patch(api, event_id, {"title": "Ещё"}, etag='"1"').status_code == 412
    assert patch(api, event_id, {"title": "Ещё"}, etag='"2"').status_code == 200


def test_patch_ignores_status_and_version_fields(owner, event_id):
    r = patch(client_for(owner), event_id, {"status": "published", "version": 50})
    assert r.status_code == 400 and Event.objects.get(pk=event_id).status == "draft"


def test_patch_empty_body_is_400(owner, event_id):
    assert patch(client_for(owner), event_id, {}).status_code == 400


def test_published_allows_only_description_and_faq(owner, event_id):
    set_status(event_id, "published")
    api = client_for(owner)
    r = patch(api, event_id, {"title": "Хак"})
    assert r.status_code == 409 and r.json()["code"] == "event_not_editable"
    ok = patch(api, event_id, {"description": "Новое описание", "faq": [{"question": "q", "answer": "a"}]})
    assert ok.status_code == 200 and ok.json()["description"] == "Новое описание"


@pytest.mark.parametrize("status", ["review", "finished", "cancelled"])
def test_other_statuses_are_not_editable(owner, event_id, status):
    set_status(event_id, status)
    assert patch(client_for(owner), event_id, {"description": "x"}).status_code == 409


def test_patch_roles(ctx, event_id):
    checker = make_user("c@example.com")
    apps.get_model("organizations", "Membership").objects.create(user=checker, organization=ctx[0], role="checker")
    assert patch(client_for(checker), event_id, {"title": "x"}).status_code == 403
    assert patch(client_for(make_user("x@example.com")), event_id, {"title": "x"}).status_code == 404
    assert patch(APIClient(), event_id, {"title": "x"}).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"title": ""}, {"title": "x" * 500}, {"title": None}, {"title": "a\x00b"},
        {"starts_at": "вчера"}, {"ends_at": None}, {"faq": "x"}, {"faq": [{"question": "q"}]},
        {"description": "x" * 6000},
    ],
)
def test_patch_garbage_is_400(owner, event_id, body):
    assert patch(client_for(owner), event_id, body).status_code == 400
    assert Event.objects.get(pk=event_id).version == 1


def test_patch_end_before_start_is_400(owner, event_id):
    r = patch(client_for(owner), event_id, {"ends_at": "2000-01-01T00:00:00Z"})
    assert r.status_code == 400 and Event.objects.get(pk=event_id).version == 1


def test_patch_body_not_an_object_is_400(owner, event_id):
    assert patch(client_for(owner), event_id, [1]).status_code == 400


def cancel_url(event_id):
    return f"/api/v1/events/{event_id}/cancel/"


def test_owner_cancels_published_event(owner, event_id):
    set_status(event_id, "published")
    r = client_for(owner).post(cancel_url(event_id), format="json")
    assert r.status_code == 202 and r.json()["status"] == "cancelled" and r["ETag"]
    assert APIClient().get(event_url(event_id)).status_code == 200
    assert APIClient().get("/api/v1/events/").json()["results"] == []
    entries = apps.get_model("audit", "AuditEntry").objects.filter(action="event.cancelled")
    assert entries.count() == 1


def test_only_published_can_be_cancelled(owner, event_id):
    r = client_for(owner).post(cancel_url(event_id), format="json")
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"


def test_cancel_twice_is_409(owner, event_id):
    set_status(event_id, "published")
    api = client_for(owner)
    assert api.post(cancel_url(event_id), format="json").status_code == 202
    assert api.post(cancel_url(event_id), format="json").status_code == 409


def test_only_owner_can_cancel(ctx, event_id):
    set_status(event_id, "published")
    membership = apps.get_model("organizations", "Membership")
    manager, checker = make_user("m@example.com"), make_user("c@example.com")
    membership.objects.create(user=manager, organization=ctx[0], role="manager")
    membership.objects.create(user=checker, organization=ctx[0], role="checker")
    assert client_for(manager).post(cancel_url(event_id), format="json").status_code == 403
    assert client_for(checker).post(cancel_url(event_id), format="json").status_code == 403
    assert client_for(make_user("x@example.com")).post(cancel_url(event_id), format="json").status_code == 404
    assert APIClient().post(cancel_url(event_id), format="json").status_code == 401
    assert Event.objects.get(pk=event_id).status == "published"


@pytest.mark.parametrize("bad_id", ["999999", "abc", "99999999999999999999999", "0"])
def test_cancel_garbage_id_is_404(owner, bad_id):
    assert client_for(owner).post(cancel_url(bad_id), format="json").status_code == 404


def test_sales_window_and_currency_defaults(owner, ctx, payload):
    api = client_for(owner)
    body = api.post(events_url(ctx[0].pk), payload, format="json").json()
    assert body["currency"] == "KGS" and body["high_demand"] is False and body["sales_start"] is None
    start = timezone.now() + timedelta(days=1)
    window = {"sales_start": start.isoformat(), "sales_end": (start + timedelta(days=10)).isoformat()}
    r = api.post(events_url(ctx[0].pk), {**payload, **window}, format="json")
    assert r.status_code == 201 and r.json()["sales_end"] is not None


@pytest.mark.parametrize("start, end", [(10, 5), (5, 5), (1, 40), (None, 40), ("x", 5), (5, "y")])
def test_bad_sales_window_is_400(owner, ctx, payload, start, end):
    now = timezone.now()

    def at(value):
        return (now + timedelta(days=value)).isoformat() if isinstance(value, int) else value

    body = {**payload, "sales_start": at(start), "sales_end": at(end)}
    assert client_for(owner).post(events_url(ctx[0].pk), body, format="json").status_code == 400


def test_patch_sales_window(owner, event_id):
    api = client_for(owner)
    end = (timezone.now() + timedelta(days=10)).isoformat()
    r = patch(api, event_id, {"sales_end": end})
    assert r.status_code == 200 and r.json()["sales_end"] is not None
    late = (timezone.now() + timedelta(days=99)).isoformat()
    assert patch(api, event_id, {"sales_end": late}, etag='"2"').status_code == 400
