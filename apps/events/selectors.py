from apps.organizations import selectors as org_selectors

from .models import Event

PUBLIC_STATUSES = {Event.Status.PUBLISHED, Event.Status.FINISHED, Event.Status.CANCELLED}


def event_visible_to(*, viewer, event_id):
    """Публичные статусы видят все; черновик и модерацию только участники организации и staff."""
    event = Event.objects.filter(pk=event_id).first()
    if event is None:
        return None
    if event.status in PUBLIC_STATUSES:
        return event
    if not getattr(viewer, "is_authenticated", False):
        return None
    if viewer.is_staff or org_selectors.membership_for(viewer, event.organization_id) is not None:
        return event
    return None
