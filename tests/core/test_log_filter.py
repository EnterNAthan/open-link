import io
import logging

import pytest

from openprospect.core import services

SECRET = "AQEDAR-very-secret-value"


@pytest.fixture
def output():
    """Capture what the configured console handler really writes."""
    handler = next(h for h in logging.getLogger().handlers if type(h) is logging.StreamHandler)
    stream = io.StringIO()
    previous = handler.setStream(stream)
    yield stream
    handler.setStream(previous)


@pytest.mark.parametrize(
    "message",
    [
        f"li_at={SECRET}",
        f"{{'name': 'li_at', 'value': '{SECRET}'}}",
        f'JSESSIONID="ajax:{SECRET}"',
        f"Cookie: bcookie={SECRET}; lang=fr",
        f"set-cookie: x={SECRET}",
        f"key sk-ant-api03-{SECRET}",
    ],
)
@pytest.mark.parametrize("logger", ["openprospect.test", "django.server", "django.request"])
def test_secrets_never_reach_the_logs(output, logger, message):
    logging.getLogger(logger).error("oops %s", message)
    try:
        raise RuntimeError(message)
    except RuntimeError:
        logging.getLogger(logger).exception("failed")

    assert SECRET not in output.getvalue()
    assert "failed" in output.getvalue()


@pytest.mark.django_db
def test_activity_log_is_masked(make_account):
    account = make_account()

    services.log_activity(account, f"li_at={SECRET}")

    assert SECRET not in account.activity.get().message
