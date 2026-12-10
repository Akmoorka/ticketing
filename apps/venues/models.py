from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


def validate_timezone(value: str) -> None:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ValidationError("Неизвестный часовой пояс (нужен IANA, например Asia/Bishkek).")


class Venue(models.Model):
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.CASCADE, related_name="venues"
    )
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=300)
    city = models.CharField(max_length=100, db_index=True)
    timezone = models.CharField(max_length=64, validators=[validate_timezone])
    created_at = models.DateTimeField(auto_now_add=True)


class SeatMap(models.Model):
    """Схема зала. Версия замораживается при публикации первого мероприятия на ней."""

    venue = models.ForeignKey(Venue, on_delete=models.CASCADE, related_name="seat_maps")
    version = models.PositiveIntegerField()
    frozen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["venue", "version"], name="uniq_seatmap_venue_version"),
            models.CheckConstraint(condition=Q(version__gte=1), name="seatmap_version_positive"),
        ]


class Section(models.Model):
    class Kind(models.TextChoices):
        SEATED = "seated", "С местами"
        STANDING = "standing", "Танцпол"

    seat_map = models.ForeignKey(SeatMap, on_delete=models.CASCADE, related_name="sections")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    capacity = models.PositiveIntegerField(null=True, blank=True)  # только для standing
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["seat_map", "name"], name="uniq_section_map_name"),
            models.CheckConstraint(
                condition=Q(kind="standing", capacity__isnull=False, capacity__gt=0)
                | Q(kind="seated", capacity__isnull=True),
                name="section_kind_capacity_consistent",
            ),
        ]


class Seat(models.Model):
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="seats")
    row = models.CharField(max_length=10)
    row_index = models.PositiveSmallIntegerField()  # порядковый номер ряда от сцены
    number = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["section", "row", "number"], name="uniq_seat_triple")
        ]
        indexes = [models.Index(fields=["section", "row_index", "number"])]
