import logging

from apps.common.log_masking import MaskSecretsFilter, mask_text
from apps.common.middleware import mask_path

TOKEN_PATH = "/api/v1/invitations/SECRETTOKEN123/accept/"


def test_mask_path_hides_invitation_token():
    assert mask_path(TOKEN_PATH) == "/api/v1/invitations/***/accept/"


def test_mask_path_leaves_other_paths_alone():
    for path in [
        "/api/v1/auth/token/",
        "/api/v1/organizations/5/invitations/",
        "/health/live/",
    ]:
        assert mask_path(path) == path
        assert mask_text(path) == path


def test_filter_masks_token_inside_log_arguments():
    record = logging.LogRecord(
        "django.request", logging.WARNING, __file__, 1, "%s: %s", ("Unauthorized", TOKEN_PATH), None
    )
    assert MaskSecretsFilter().filter(record)
    assert "SECRETTOKEN123" not in record.getMessage()
    assert "invitations/***/accept" in record.getMessage()


def test_console_handler_from_settings_masks_django_request_warning():
    console = next(h for h in logging.getLogger().handlers if h.get_name() == "console")
    record = logging.LogRecord(
        "django.request", logging.WARNING, __file__, 1, "%s: %s", ("Unauthorized", TOKEN_PATH), None
    )
    assert console.filter(record)
    assert "SECRETTOKEN123" not in record.getMessage()
    assert "invitations/***/accept" in record.getMessage()
