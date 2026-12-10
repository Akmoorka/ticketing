import io
import re
from datetime import timedelta

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.events import services
from apps.events.models import Event
from apps.organizations import services as org_services
from apps.venues import services as venue_services

pytestmark = pytest.mark.django_db
NAME_RE = re.compile(r"posters/[0-9a-f]{32}\.(jpg|png|webp)$")


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def make_user(email):
    return get_user_model().objects.create_user(email=email, password="Str0ng-pass-phrase-2026")


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def owner():
    return make_user("owner@example.com")


@pytest.fixture
def org(owner):
    return org_services.organization_create(user=owner, name="Орг", slug="org")


@pytest.fixture
def event(owner, org):
    venue = venue_services.venue_create(
        actor=owner, organization_id=org.pk, name="З", address="а", city="Ош", timezone="Asia/Bishkek"
    )
    sm = venue_services.seat_map_create(
        actor=owner, venue_id=venue.pk, sections=[{"name": "Т", "kind": "standing", "capacity": 10}]
    )
    start = timezone.now() + timedelta(days=30)
    return services.event_create(
        actor=owner, organization_id=org.pk, venue_id=venue.pk, seat_map_id=sm.pk, title="К",
        category="c", starts_at=start, ends_at=start + timedelta(hours=1),
    )


def image_bytes(fmt="JPEG", size=(800, 600), mode="RGB"):
    buffer = io.BytesIO()
    Image.new(mode, size, "red" if mode == "RGB" else 0).save(buffer, fmt)
    return buffer.getvalue()


def upload(api, event_id, content, name="poster.jpg", content_type="image/jpeg"):
    file = SimpleUploadedFile(name, content, content_type=content_type)
    return api.post(f"/api/v1/events/{event_id}/poster/", {"file": file}, format="multipart")


@pytest.mark.parametrize("fmt, name", [("JPEG", "p.jpg"), ("PNG", "p.png"), ("WEBP", "p.webp")])
def test_valid_formats_are_accepted(owner, event, fmt, name):
    r = upload(client_for(owner), event.pk, image_bytes(fmt), name=name)
    assert r.status_code == 200 and r["ETag"] == '"2"'
    assert NAME_RE.search(r.json()["poster_url"])
    assert Event.objects.get(pk=event.pk).version == 2


def test_server_chooses_file_name(owner, event):
    r = upload(client_for(owner), event.pk, image_bytes(), name="../../evil.php.jpg")
    assert r.status_code == 200 and "evil" not in r.json()["poster_url"]


def test_format_comes_from_content_not_from_name(owner, event):
    r = upload(client_for(owner), event.pk, image_bytes("PNG"), name="fake.jpg", content_type="image/jpeg")
    assert r.status_code == 200 and r.json()["poster_url"].endswith(".png")


def test_preview_is_generated_in_background(owner, event, django_capture_on_commit_callbacks):
    api = client_for(owner)
    with django_capture_on_commit_callbacks(execute=True):
        assert upload(api, event.pk, image_bytes(size=(1600, 1200))).status_code == 200
    detail = api.get(f"/api/v1/events/{event.pk}/").json()
    assert detail["poster_preview_url"]
    preview = Event.objects.get(pk=event.pk).poster_preview
    with preview.open("rb") as handle:
        image = Image.open(handle)
        assert image.format == "JPEG" and max(image.size) <= 400


def test_new_upload_resets_preview_until_task_runs(owner, event):
    api = client_for(owner)
    upload(api, event.pk, image_bytes())
    assert api.get(f"/api/v1/events/{event.pk}/").json()["poster_preview_url"] is None


def test_not_allowed_or_broken_files_are_400(owner, event):
    api = client_for(owner)
    bad = {
        "gif": image_bytes("GIF"),
        "text": b"hello, I am not an image",
        "empty": b"",
        "html": b"<html><script>alert(1)</script></html>",
        "jpeg header only": b"\xff\xd8\xff\xe0",
    }
    for label, content in bad.items():
        r = upload(api, event.pk, content, name="poster.jpg")
        assert r.status_code == 400, label
    assert Event.objects.get(pk=event.pk).poster.name in ("", None)


def test_file_over_5mb_is_400(owner, event):
    big = b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024)
    assert upload(client_for(owner), event.pk, big).status_code == 400


def test_huge_dimensions_are_400(owner, event):
    bomb = image_bytes("PNG", size=(7000, 7000), mode="1")
    assert upload(client_for(owner), event.pk, bomb, name="p.png").status_code == 400


def test_missing_file_or_wrong_body_is_400_or_415(owner, event):
    api = client_for(owner)
    url = f"/api/v1/events/{event.pk}/poster/"
    assert api.post(url, {}, format="multipart").status_code == 400
    assert api.post(url, {"file": "just text"}, format="multipart").status_code == 400
    assert api.post(url, {"file": 1}, format="json").status_code == 415


def test_roles(org, event):
    checker = make_user("c@example.com")
    apps.get_model("organizations", "Membership").objects.create(user=checker, organization=org, role="checker")
    content = image_bytes()
    assert upload(client_for(checker), event.pk, content).status_code == 403
    assert upload(client_for(make_user("x@example.com")), event.pk, content).status_code == 404
    assert upload(APIClient(), event.pk, content).status_code == 401


def test_statuses(owner, event):
    api = client_for(owner)
    Event.objects.filter(pk=event.pk).update(status="published")
    assert upload(api, event.pk, image_bytes()).status_code == 200
    for status in ("review", "finished", "cancelled"):
        Event.objects.filter(pk=event.pk).update(status=status)
        assert upload(api, event.pk, image_bytes()).status_code == 409


@pytest.mark.parametrize("bad_id", ["999999", "abc", "99999999999999999999999", "0"])
def test_unknown_event_is_404(owner, bad_id):
    assert upload(client_for(owner), bad_id, image_bytes()).status_code == 404
