import io
import logging
import uuid

from celery import shared_task
from django.core.files.base import ContentFile
from django.db.models import F
from django.utils import timezone
from PIL import Image

from .models import Event

logger = logging.getLogger(__name__)
PREVIEW_SIZE = (400, 400)


@shared_task
def generate_poster_preview(event_id: int, poster_name: str) -> None:
    """Превью афиши: перекодируем в JPEG (это заодно убирает EXIF). Устаревшие задачи пропускаем."""
    event = Event.objects.filter(pk=event_id, poster=poster_name).first()
    if event is None:
        return
    try:
        with event.poster.open("rb") as source:
            image = Image.open(source)
            image.load()
        image = image.convert("RGB")
        image.thumbnail(PREVIEW_SIZE)
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=80)
    except Exception:
        logger.exception("poster preview failed for event %s", event_id)
        return
    storage = Event._meta.get_field("poster_preview").storage
    name = storage.save(f"posters/previews/{uuid.uuid4().hex}.jpg", ContentFile(buffer.getvalue()))
    if not Event.objects.filter(pk=event_id, poster=poster_name).update(poster_preview=name):
        storage.delete(name)


@shared_task
def finish_ended_events() -> int:
    """Периодическая задача: опубликованные мероприятия после ends_at становятся finished.
    Один UPDATE, поэтому безопасно запускать повторно и в двух воркерах сразу."""
    return Event.objects.filter(
        status=Event.Status.PUBLISHED, ends_at__lt=timezone.now()
    ).update(status=Event.Status.FINISHED, version=F("version") + 1)
