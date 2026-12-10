from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db.models import DecimalField, Min, OuterRef, Q, Subquery

from apps.organizations import selectors as org_selectors

from .models import Event, TicketType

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


def catalog_queryset(
    *, q=None, city=None, category=None, starts_from=None, starts_before=None, price_max=None,
    available=None,
):
    """Публичный каталог: только опубликованные; поиск = FTS (русский) ИЛИ триграммы (опечатки)."""
    min_price = Subquery(
        TicketType.objects.filter(event=OuterRef("pk"))
        .order_by()
        .values("event")
        .annotate(cheapest=Min("price"))
        .values("cheapest")[:1],
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    qs = Event.objects.filter(status=Event.Status.PUBLISHED).annotate(min_price=min_price)
    if q:
        vector = SearchVector("title", "description", config="russian")
        qs = qs.annotate(search=vector).filter(
            Q(search=SearchQuery(q, config="russian")) | Q(title__trigram_similar=q)
        )
    if city:
        qs = qs.filter(city__iexact=city)
    if category:
        qs = qs.filter(category=category)
    if starts_from is not None:
        qs = qs.filter(starts_at__gte=starts_from)
    if starts_before is not None:
        qs = qs.filter(starts_at__lt=starts_before)
    if price_max is not None:
        qs = qs.filter(min_price__lte=price_max)
    if available:
        qs = qs.filter(sold_out=False)
    return qs
