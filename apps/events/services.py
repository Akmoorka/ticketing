import uuid

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from apps.audit import services as audit
from apps.organizations import selectors as org_selectors
from apps.venues import selectors as venue_selectors
from apps.venues import services as venue_services

from .exceptions import (
    EventNotEditable,
    EventNotFound,
    InvalidEvent,
    InvalidTransition,
    OrganizationNotApproved,
    RoleNotAllowed,
    VersionMismatch,
)
from . import tasks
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
    starts_at, ends_at, description="", faq=None, sales_start=None, sales_end=None,
) -> Event:
    _check_can_manage(actor, organization_id)
    if not venue_selectors.venue_in_organization(venue_id=venue_id, organization_id=organization_id):
        raise InvalidEvent("Площадка не найдена в этой организации.")
    if not venue_selectors.seat_map_in_venue(seat_map_id=seat_map_id, venue_id=venue_id):
        raise InvalidEvent("Схема зала не относится к этой площадке.")
    if ends_at <= starts_at:
        raise InvalidEvent("Окончание должно быть позже начала.")
    _validate_sales_window(starts_at, sales_start, sales_end)
    event = Event.objects.create(
        organization_id=organization_id, venue_id=venue_id, seat_map_id=seat_map_id,
        title=title, category=category, starts_at=starts_at, ends_at=ends_at,
        description=description, faq=faq or [],
        city=venue_selectors.venue_city(venue_id=venue_id),
        sales_start=sales_start, sales_end=sales_end,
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


def _get_event(event_id) -> Event:
    event = Event.objects.filter(pk=event_id).first()
    if event is None:
        raise EventNotFound()
    return event


def _transition(event_id, *, from_status, to_status, **extra) -> None:
    """Условный UPDATE: если статус уже сменили параллельно, строк будет 0."""
    rows = Event.objects.filter(pk=event_id, status=from_status).update(
        status=to_status, version=F("version") + 1, **extra
    )
    if rows != 1:
        raise InvalidTransition(f"Переход {from_status} → {to_status} невозможен.")


@transaction.atomic
def event_submit_for_review(*, actor, event_id) -> Event:
    event = _get_event(event_id)
    _check_can_manage(actor, event.organization_id)
    ticket_types = list(TicketType.objects.filter(event=event))
    if not ticket_types:
        raise InvalidEvent("Нужна хотя бы одна категория билетов.")
    if event.starts_at <= timezone.now():
        raise InvalidEvent("Начало мероприятия должно быть в будущем.")
    for ticket_type in ticket_types:
        if ticket_type.sales_end and ticket_type.sales_end > event.starts_at:
            raise InvalidEvent(
                f"Продажи категории «{ticket_type.name}» должны закончиться до начала мероприятия."
            )
    if not org_selectors.organization_is_approved(event.organization_id):
        raise OrganizationNotApproved()
    _transition(event.pk, from_status=Event.Status.DRAFT, to_status=Event.Status.REVIEW)
    audit.record(
        actor=actor, action="event.submitted", object_type="event",
        object_id=event.pk, organization_id=event.organization_id,
    )
    event.refresh_from_db()
    return event


def _check_moderator(actor):
    if not actor.is_staff:
        raise RoleNotAllowed()


@transaction.atomic
def event_approve(*, actor, event_id) -> Event:
    _check_moderator(actor)
    event = _get_event(event_id)
    if not org_selectors.organization_is_approved(event.organization_id):
        raise OrganizationNotApproved()
    _transition(
        event.pk, from_status=Event.Status.REVIEW, to_status=Event.Status.PUBLISHED,
        published_at=timezone.now(), moderation_comment="",
    )
    venue_services.seat_map_freeze(seat_map_id=event.seat_map_id)
    audit.record(
        actor=actor, action="event.approved", object_type="event",
        object_id=event.pk, organization_id=event.organization_id,
    )
    event.refresh_from_db()
    return event


@transaction.atomic
def event_reject(*, actor, event_id, comment) -> Event:
    _check_moderator(actor)
    comment = (comment or "").strip()
    if not comment:
        raise InvalidEvent("Причина отклонения обязательна.")
    event = _get_event(event_id)
    _transition(
        event.pk, from_status=Event.Status.REVIEW, to_status=Event.Status.DRAFT,
        moderation_comment=comment,
    )
    audit.record(
        actor=actor, action="event.rejected", object_type="event",
        object_id=event.pk, organization_id=event.organization_id, data={"comment": comment},
    )
    event.refresh_from_db()
    return event


EDITABLE_WHEN_PUBLISHED = {"description", "faq"}


@transaction.atomic
def event_update(*, actor, event_id, expected_version, changes) -> Event:
    event = _get_event(event_id)
    _check_can_manage(actor, event.organization_id)
    if event.version != expected_version:
        raise VersionMismatch()
    if not changes:
        raise InvalidEvent("Не указано ни одного поля для изменения.")
    if event.status == Event.Status.PUBLISHED:
        if set(changes) - EDITABLE_WHEN_PUBLISHED:
            raise EventNotEditable("У опубликованного мероприятия можно менять только описание и FAQ.")
    elif event.status != Event.Status.DRAFT:
        raise EventNotEditable("В этом статусе мероприятие не редактируется.")
    starts = changes.get("starts_at", event.starts_at)
    ends = changes.get("ends_at", event.ends_at)
    if ends <= starts:
        raise InvalidEvent("Окончание должно быть позже начала.")
    _validate_sales_window(
        starts, changes.get("sales_start", event.sales_start), changes.get("sales_end", event.sales_end)
    )
    rows = Event.objects.filter(
        pk=event.pk, version=expected_version, status=event.status
    ).update(version=F("version") + 1, **changes)
    if rows != 1:
        raise VersionMismatch()
    audit.record(
        actor=actor, action="event.updated", object_type="event",
        object_id=event.pk, organization_id=event.organization_id,
        data={"fields": sorted(changes)},
    )
    event.refresh_from_db()
    return event


MAX_POSTER_BYTES = 5 * 1024 * 1024
MAX_POSTER_PIXELS = 40_000_000
POSTER_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
POSTER_STATUSES = {Event.Status.DRAFT, Event.Status.PUBLISHED}


def _validate_poster(uploaded_file) -> str:
    """Проверяем содержимое, а не имя и Content-Type. Возвращает расширение для сохранения."""
    if uploaded_file.size > MAX_POSTER_BYTES:
        raise InvalidEvent("Файл больше 5 МБ.")
    try:
        image = Image.open(uploaded_file)
        fmt = image.format
        width, height = image.size
        if fmt not in POSTER_FORMATS:
            raise InvalidEvent("Допустимы только JPEG, PNG и WebP.")
        if width * height > MAX_POSTER_PIXELS:
            raise InvalidEvent("Изображение слишком большое по размеру в пикселях.")
        image.verify()
    except InvalidEvent:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise InvalidEvent("Файл не является корректным изображением.")
    uploaded_file.seek(0)
    return POSTER_FORMATS[fmt]


@transaction.atomic
def event_poster_set(*, actor, event_id, uploaded_file) -> Event:
    event = _get_event(event_id)
    _check_can_manage(actor, event.organization_id)
    if event.status not in POSTER_STATUSES:
        raise EventNotEditable("В этом статусе афишу менять нельзя.")
    extension = _validate_poster(uploaded_file)
    storage = Event._meta.get_field("poster").storage
    name = storage.save(f"posters/{uuid.uuid4().hex}.{extension}", uploaded_file)
    rows = Event.objects.filter(pk=event.pk, status=event.status).update(
        poster=name, poster_preview="", version=F("version") + 1
    )
    if rows != 1:
        storage.delete(name)
        raise InvalidTransition("Статус мероприятия изменился.")
    audit.record(
        actor=actor, action="event.poster_uploaded", object_type="event",
        object_id=event.pk, organization_id=event.organization_id,
    )
    transaction.on_commit(lambda: tasks.generate_poster_preview.delay(event.pk, name), robust=True)
    event.refresh_from_db()
    return event


@transaction.atomic
def event_cancel(*, actor, event_id) -> Event:
    """Отмена опубликованного мероприятия, только owner. Возвраты билетов подключит КТ-5."""
    event = _get_event(event_id)
    membership = org_selectors.membership_for(actor, event.organization_id)
    if membership is None:
        raise EventNotFound()
    if membership.role != "owner":
        raise RoleNotAllowed()
    _transition(event.pk, from_status=Event.Status.PUBLISHED, to_status=Event.Status.CANCELLED)
    audit.record(
        actor=actor, action="event.cancelled", object_type="event",
        object_id=event.pk, organization_id=event.organization_id,
    )
    event.refresh_from_db()
    return event


def event_set_sold_out(*, event_id, sold_out: bool) -> None:
    """Вызывает модуль заказов: все места заняты или снова появились свободные.
    Это производный флаг, версию мероприятия он не меняет."""
    Event.objects.filter(pk=event_id).update(sold_out=sold_out)


def _validate_sales_window(starts_at, sales_start, sales_end) -> None:
    """Окно продаж мероприятия: sales_start < sales_end <= starts_at (оба края необязательны)."""
    if sales_start and sales_end and sales_start >= sales_end:
        raise InvalidEvent("Начало продаж должно быть раньше их окончания.")
    if sales_end and sales_end > starts_at:
        raise InvalidEvent("Продажи должны закончиться не позже начала мероприятия.")
