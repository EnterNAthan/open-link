"""Mask secrets in every log record and activity log message."""

import logging
import re
import traceback

# A session cookie can be printed in many shapes (header, dict, JSON): drop the whole text.
_SESSION_COOKIE = re.compile(r"li_at|jsessionid", re.IGNORECASE)
_COOKIE_HEADER = re.compile(r"""((?:set-)?cookie["']?\s*[:=]).*""", re.IGNORECASE)
_API_KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")

MASKED = "[masqué : cookie de session]"


def mask(text: str) -> str:
    if _SESSION_COOKIE.search(text):
        return MASKED
    text = _COOKIE_HEADER.sub(r"\1 [masqué]", text)
    return _API_KEY.sub("sk-ant-[masqué]", text)


class SecretFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask(record.getMessage())
        record.args = None
        if record.exc_info:
            record.exc_text = "".join(traceback.format_exception(*record.exc_info)).rstrip()
            record.exc_info = None
        if record.exc_text:
            record.exc_text = mask(record.exc_text)
        if record.stack_info:
            record.stack_info = mask(record.stack_info)
        return True
