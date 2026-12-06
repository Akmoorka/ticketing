from django.db import transaction

from apps.audit import services as audit
from apps.organizations import selectors as org_selectors
from apps.venues import selectors as venue_selectors

from .exceptions import EventNotEditable, EventNotFound, InvalidEvent, RoleNotAllowed
from .models import Event, TicketType

MANAGE_ROLES = {"owner", "manager"}


def _check_can_manage(actor, organization_id):
    membership = org_selectors.membership_for(actor, organization_id)
    if membership is None:
        raise EventNotFound()
    if membership.role not in MANAGE_ROLES:
        raise RoleNotAllowed()


@transaction.atomic
def event_create(
    *, actor, organization_id, venue_id, seat_map_id, title, category,
    starts_at, ends_at, description="", faq=None,
) -> Event:
    _check_can_manage(actor, organization_id)
    if not venue_selectors.venue_in_organization(venue_id=venue_id, organization_id=organization_id):
        raise InvalidEvent("Площадка не найдена в этой организации.")
    if not venue_selectors.seat_map_in_venue(seat_map_id=seat_map_id, venue_id=venue_id):
        raise InvalidEvent("Схема зала не относится к этой площадке.")
    if ends_at <= starts_at:
        raise InvalidEvent("Окончание должно быть позже начала.")
    event = Event.objects.create(
        organization_id=organization_id, venue_id=venue_id, seat_map_id=seat_map_id,
        title=title, category=category, starts_at=starts_at, ends_at=ends_at,
        description=description, faq=faq or [],
    )
    audit.record(
        actor=actor, action="event.created", object_type="event",
        object_id=event.pk, organization_id=organization_id,
    )
    return event


@transaction.atomic
def ticket_type_create(
    *, actor, event_id, name, price, section_id=None, quantity_limit=None,
    sales_start=None, sales_end=None,
) -> TicketType:
    event = Event.objects.filter(pk=event_id).first()
    if event is None:
        raise EventNotFound()
    _check_can_manage(actor, event.organization_id)
    if event.status != Event.Status.DRAFT:
        raise EventNotEditable("Категории билетов меняются только в черновике.")
    if price < 0:
        raise InvalidEvent("Цена не может быть отрицательной.")
    if sales_start and sales_end and sales_end <= sales_start:
        raise InvalidEvent("Конец продаж должен быть позже начала.")
    if section_id is not None and not venue_selectors.section_in_seat_map(
        section_id=section_id, seat_map_id=event.seat_map_id
    ):
        raise InvalidEvent("Секция не относится к схеме зала мероприятия.")
    if TicketType.objects.filter(event=event, name=name).exists():
        raise InvalidEvent("Категория с таким названием уже есть.")
    ticket_type = TicketType.objects.create(
        event=event, name=name, price=price, section_id=section_id,
        quantity_limit=quantity_limit, sales_start=sales_start, sales_end=sales_end,
    )
    audit.record(
        actor=actor, action="ticket_type.created", object_type="ticket_type",
        object_id=ticket_type.pk, organization_id=event.organization_id,
    )
    return ticket_type
