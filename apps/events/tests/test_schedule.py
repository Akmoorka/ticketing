from celery import current_app

from apps.events.tasks import finish_ended_events


def test_finish_task_is_in_beat_schedule():
    entry = current_app.conf.beat_schedule["finish-ended-events"]
    assert entry["task"] == finish_ended_events.name
    assert entry["schedule"] == 300.0
