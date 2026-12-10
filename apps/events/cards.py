from django.core.cache import cache
from rest_framework import serializers

CARD_TTL = 300


class EventCardSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    category = serializers.CharField()
    city = serializers.CharField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    min_price = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)


def cards_for(events):
    """Карточки из кэша; ключ содержит version, поэтому любое изменение мероприятия обходит старый кэш."""
    keys = {e.pk: f"event_card:{e.pk}:{e.version}" for e in events}
    cached = cache.get_many(list(keys.values()))
    cards, fresh = [], {}
    for event in events:
        key = keys[event.pk]
        card = cached.get(key)
        if card is None:
            card = dict(EventCardSerializer(event).data)
            fresh[key] = card
        cards.append(card)
    if fresh:
        cache.set_many(fresh, CARD_TTL)
    return cards
