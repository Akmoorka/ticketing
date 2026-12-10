import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.organizations import services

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


def url(org_id, name):
    return f"/api/v1/moderation/organizations/{org_id}/{name}/"


@pytest.fixture
def owner():
    return make_user("owner@example.com")


@pytest.fixture
def moderator():
    return make_user("mod@example.com", staff=True)


@pytest.fixture
def org(owner):
    return services.organization_create(user=owner, name="Орг", slug="org")


def test_new_organization_is_pending(org):
    assert org.status == "pending"


def test_approve_then_block_then_approve_again(moderator, org):
    api = client_for(moderator)
    r = api.post(url(org.pk, "approve"), format="json")
    assert r.status_code == 200 and r.json() == {"id": org.pk, "status": "approved"}
    r = api.post(url(org.pk, "block"), {"reason": "жалобы"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "blocked"
    assert api.post(url(org.pk, "approve"), format="json").json()["status"] == "approved"


def test_repeated_transition_is_409(moderator, org):
    api = client_for(moderator)
    api.post(url(org.pk, "approve"), format="json")
    r = api.post(url(org.pk, "approve"), format="json")
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"


def test_non_staff_is_403_and_anonymous_401(owner, org):
    assert client_for(owner).post(url(org.pk, "approve"), format="json").status_code == 403
    assert client_for(owner).post(url(org.pk, "block"), format="json").status_code == 403
    assert APIClient().post(url(org.pk, "approve"), format="json").status_code == 401
    org.refresh_from_db()
    assert org.status == "pending"


@pytest.mark.parametrize("org_id", ["999999", "abc", "99999999999999999999999", "0"])
def test_unknown_or_garbage_org_is_404(moderator, org_id):
    assert client_for(moderator).post(url(org_id, "approve"), format="json").status_code == 404


@pytest.mark.parametrize("body", [{"reason": "x" * 600}, {"reason": ["a"]}, {"reason": "a\x00b"}, [1]])
def test_block_garbage_is_400(moderator, org, body):
    assert client_for(moderator).post(url(org.pk, "block"), body, format="json").status_code == 400
    org.refresh_from_db()
    assert org.status == "pending"


def test_audit_entries_carry_organization_id(moderator, org):
    api = client_for(moderator)
    api.post(url(org.pk, "approve"), format="json")
    api.post(url(org.pk, "block"), {"reason": "спам"}, format="json")
    entries = apps.get_model("audit", "AuditEntry").objects.filter(object_type="organization")
    assert {e.action for e in entries} >= {"organization.approved", "organization.blocked"}
    assert all(e.organization_id == org.pk for e in entries.filter(action__startswith="organization.a"))
    assert entries.get(action="organization.blocked").data == {"reason": "спам"}
