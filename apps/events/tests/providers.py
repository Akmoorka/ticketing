"""Поддельный поставщик занятости для тестов: данные кладёт сам тест."""
DATA = {}


def fake(event_id):
    return DATA.get(event_id, {})
