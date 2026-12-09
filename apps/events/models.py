from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.db import models
from django.db.models import F, Q


class Event(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        REVIEW = "review", "На модерации"
        PUBLISHED = "published", "Опубликовано"
        FINISHED = "finished", "Завершено"
        CANCELLED = "cancelled", "Отменено"

    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="events"
    )
    venue = models.ForeignKey("venues.Venue", on_delete=models.PROTECT, related_name="events")
    seat_map = models.ForeignKey("venues.SeatMap", on_delete=models.PROTECT, related_name="events")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=50, db_index=True)
    city = models.CharField(max_length=100, blank=True, default="", db_index=True)
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField()
    faq = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    moderation_comment = models.TextField(blank=True)
    poster = models.FileField(upload_to="posters/", blank=True, default="")
    poster_preview = models.FileField(upload_to="posters/previews/", blank=True, default="")
    sold_out = models.BooleanField(default=False, db_index=True)
    currency = models.CharField(max_length=3, default="KGS")
    sales_start = models.DateTimeField(null=True, blank=True)
    sales_end = models.DateTimeField(null=True, blank=True)
    high_demand = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="event_ends_after_start"
            ),
            models.CheckConstraint(
                condition=Q(sales_start__isnull=True)
                | Q(sales_end__isnull=True)
                | Q(sales_start__lt=F("sales_end")),
                name="event_sales_window_valid",
            ),
            models.CheckConstraint(
                condition=Q(sales_end__isnull=True) | Q(sales_end__lte=F("starts_at")),
                name="event_sales_end_before_start",
            ),
        ]
        indexes = [
            GinIndex(SearchVector("title", "description", config="russian"), name="event_fts_gin"),
            GinIndex(fields=["title"], opclasses=["gin_trgm_ops"], name="event_title_trgm_gin"),
            models.Index(fields=["status", "starts_at"], name="event_status_starts_idx"),
        ]


class TicketType(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="ticket_types")
    section = models.ForeignKey(
        "venues.Section", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    quantity_limit = models.PositiveIntegerField(null=True, blank=True)
    sales_start = models.DateTimeField(null=True, blank=True)
    sales_end = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "name"], name="ticket_type_unique_name"),
            models.CheckConstraint(condition=Q(price__gte=0), name="ticket_type_price_gte_0"),
            models.CheckConstraint(
                condition=Q(sales_start__isnull=True)
                | Q(sales_end__isnull=True)
                | Q(sales_end__gt=F("sales_start")),
                name="ticket_type_window_valid",
            ),
        ]
