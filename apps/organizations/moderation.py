"""Модерация организаций платформой (только staff): approve и block."""
from django.db import transaction

from apps.audit import services as audit

from .exceptions import ModeratorRequired, OrganizationMissing, StatusUnchanged
from .models import Organization

S = Organization.Status


def _set_status(*, actor, organization_id, allowed_from, to_status, action, data=None):
    if not actor.is_staff:
        raise ModeratorRequired()
    with transaction.atomic():
        rows = Organization.objects.filter(
            pk=organization_id, status__in=allowed_from
        ).update(status=to_status)
        if rows == 0:
            if not Organization.objects.filter(pk=organization_id).exists():
                raise OrganizationMissing()
            raise StatusUnchanged()
        audit.record(
            actor=actor, action=action, object_type="organization",
            object_id=organization_id, organization_id=organization_id, data=data,
        )
        return Organization.objects.get(pk=organization_id)


def organization_approve(*, actor, organization_id) -> Organization:
    return _set_status(
        actor=actor, organization_id=organization_id,
        allowed_from=[S.PENDING, S.BLOCKED], to_status=S.APPROVED, action="organization.approved",
    )


def organization_block(*, actor, organization_id, reason="") -> Organization:
    return _set_status(
        actor=actor, organization_id=organization_id,
        allowed_from=[S.PENDING, S.APPROVED], to_status=S.BLOCKED, action="organization.blocked",
        data={"reason": reason} if reason else None,
    )
