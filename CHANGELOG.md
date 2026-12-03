# Changelog

Формат: [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/), версии по [SemVer](https://semver.org/lang/ru/).

## [Unreleased]

### КТ-1: аккаунты, организации, приглашения
- Регистрация, подтверждение email, JWT вход/обновление/выход, `DELETE /me/` с анонимизацией.
- Лимиты: 10 регистраций в час с IP, 5 неудачных входов за 5 минут на пару IP + email.
- Организации (статус `pending`), роли owner/manager/checker, приглашения (хэш токена, 72 часа, одноразовые).
- Смена роли и удаление участников, защита последнего владельца, журнал аудита.
- Порт отправителя писем, письмо не уходит дважды.
- Единый конверт ошибок `{message, code, extra}`, токен приглашения маскируется в логах.

### Added
- Каркас проекта: Django 6.1, настройки `base`/`dev`/`test`/`prod`, pytest.
- `docker-compose.yml`: web (gunicorn), worker, beat, db (PostgreSQL 17), redis, mailpit.
- Логи с `request_id` и заголовок `X-Request-ID`.
- Проверки здоровья `/health/live/` и `/health/ready/`.
- Swagger UI `/api/v1/docs/` и схема OpenAPI.
- Скрипты `check_all.sh`, `check_layers.sh`, `check_history.sh`.
- `AGENTS.md`, `docs/architecture.md` и первые четыре ADR.
