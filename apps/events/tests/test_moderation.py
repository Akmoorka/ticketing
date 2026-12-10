from datetime import timedelta

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.events import services
from apps.events.exceptions import (
    EventNotFound,
    InvalidEvent,
    InvalidTransition,
    OrganizationNotApproved,
    RoleNotAllowed,
)
from apps.events.models import Event
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db
PW = "Str0ng-pass-phrase-2026"


def user(email, staff=False):
    u = get_user_model().objects.create_user(email=email, password=PW)
    if staff:
        u.is_staff = True
        u.save()
    return u


@pytest.fixture
def owner():
    return user("owner@example.com")


@pytest.fixture
def moderator():
    return user("mod@example.com", staff=True)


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


def approve_org(event):
    org = apps.get_model("organizations", "Organization")
    org.objects.filter(pk=event.organization_id).update(status="approved")


def submitted(owner, draft):
    approve_org(draft)
    services.ticket_type_create(actor=owner, event_id=draft.pk, name="A", price=1)
    return services.event_submit_for_review(actor=owner, event_id=draft.pk)


def test_submit_needs_ticket_type(owner, draft):
    with pytest.raises(InvalidEvent):
        services.event_submit_for_review(actor=owner, event_id=draft.pk)


def test_submit_moves_to_review_and_bumps_version(owner, draft):
    e = submitted(owner, draft)
    assert e.status == "review" and e.version == 2


def test_submit_twice_is_invalid_transition(owner, draft):
    submitted(owner, draft)
    with pytest.raises(InvalidTransition):
        services.event_submit_for_review(actor=owner, event_id=draft.pk)


def test_checker_and_outsider_cannot_submit(owner, draft):
    services.ticket_type_create(actor=owner, event_id=draft.pk, name="A", price=1)
    checker = user("c@example.com")
    apps.get_model("organizations", "Membership").objects.create(
        user=checker, organization_id=draft.organization_id, role="checker"
    )
    with pytest.raises(RoleNotAllowed):
        services.event_submit_for_review(actor=checker, event_id=draft.pk)
    with pytest.raises(EventNotFound):
        services.event_submit_for_review(actor=user("x@example.com"), event_id=draft.pk)


def test_approve_publishes_and_freezes_seat_map(owner, moderator, draft):
    submitted(owner, draft)
    approve_org(draft)
    e = services.event_approve(actor=moderator, event_id=draft.pk)
    assert e.status == "published" and e.published_at is not None
    frozen = apps.get_model("venues", "SeatMap").objects.get(pk=draft.seat_map_id).frozen_at
    assert frozen is not None


def test_approve_requires_staff(owner, draft):
    submitted(owner, draft)
    approve_org(draft)
    with pytest.raises(RoleNotAllowed):
        services.event_approve(actor=owner, event_id=draft.pk)
    assert Event.objects.get(pk=draft.pk).status == "review"


def test_approve_blocked_for_unapproved_organization(owner, moderator, draft):
    submitted(owner, draft)
    org = apps.get_model("organizations", "Organization")
    org.objects.filter(pk=draft.organization_id).update(status="blocked")
    with pytest.raises(OrganizationNotApproved):
        services.event_approve(actor=moderator, event_id=draft.pk)
    assert Event.objects.get(pk=draft.pk).status == "review"


def test_approve_draft_is_invalid_transition(moderator, draft):
    approve_org(draft)
    with pytest.raises(InvalidTransition):
        services.event_approve(actor=moderator, event_id=draft.pk)


def test_reject_returns_to_draft_with_comment(owner, moderator, draft):
    submitted(owner, draft)
    e = services.event_reject(actor=moderator, event_id=draft.pk, comment="  Нет описания  ")
    assert e.status == "draft" and e.moderation_comment == "Нет описания"
    entry = apps.get_model("audit", "AuditEntry").objects.get(action="event.rejected")
    assert entry.data == {"comment": "Нет описания"}


def test_reject_needs_comment_and_staff(owner, moderator, draft):
    submitted(owner, draft)
    with pytest.raises(InvalidEvent):
        services.event_reject(actor=moderator, event_id=draft.pk, comment="   ")
    with pytest.raises(RoleNotAllowed):
        services.event_reject(actor=owner, event_id=draft.pk, comment="x")


def test_can_edit_ticket_types_again_after_reject(owner, moderator, draft):
    submitted(owner, draft)
    services.event_reject(actor=moderator, event_id=draft.pk, comment="правки")
    assert services.ticket_type_create(actor=owner, event_id=draft.pk, name="B", price=2)


def test_submit_requires_approved_organization(owner, draft):
    services.ticket_type_create(actor=owner, event_id=draft.pk, name="A", price=1)
    with pytest.raises(OrganizationNotApproved):
        services.event_submit_for_review(actor=owner, event_id=draft.pk)
    assert Event.objects.get(pk=draft.pk).status == "draft"


def test_submit_requires_future_start(owner, draft):
    approve_org(draft)
    services.ticket_type_create(actor=owner, event_id=draft.pk, name="A", price=1)
    past = timezone.now() - timedelta(days=1)
    Event.objects.filter(pk=draft.pk).update(starts_at=past, ends_at=past + timedelta(hours=1))
    with pytest.raises(InvalidEvent):
        services.event_submit_for_review(actor=owner, event_id=draft.pk)


def test_submit_requires_sales_to_end_before_event_start(owner, draft):
    approve_org(draft)
    late = draft.starts_at + timedelta(hours=1)
    services.ticket_type_create(actor=owner, event_id=draft.pk, name="A", price=1, sales_end=late)
    with pytest.raises(InvalidEvent):
        services.event_submit_for_review(actor=owner, event_id=draft.pk)
    assert Event.objects.get(pk=draft.pk).status == "draft"
