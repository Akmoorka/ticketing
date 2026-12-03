import logging
import re

# Токен приглашения лежит в пути /invitations/<токен>/accept/
SECRET_IN_TEXT = re.compile(r"(/invitations/)[^/\s]+(/accept/?)")


def mask_text(text: str) -> str:
    return SECRET_IN_TEXT.sub(r"\1***\2", text)


class MaskSecretsFilter(logging.Filter):
    """Маскирует токены в тексте любой записи (в том числе из django.request)."""

    def filter(self, record):
        message = record.getMessage()
        masked = mask_text(message)
        if masked != message:
            record.msg, record.args = masked, ()
        return True
