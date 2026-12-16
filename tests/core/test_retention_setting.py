"""LEAD_RETENTION_DAYS: 0 or a negative number would erase every lead, so it is refused."""

import os
import subprocess
import sys

import pytest
from django.conf import settings


def check(tmp_path, value: str | None) -> subprocess.CompletedProcess:
    # The real settings, not config.test_settings. An empty secret in .env cannot interfere.
    environment = {
        **os.environ,
        "APP_SECRET": "secret-for-this-test",
        "DJANGO_SETTINGS_MODULE": "config.settings",
        "DATA_DIR": str(tmp_path),
    }
    environment.pop("LEAD_RETENTION_DAYS", None)
    if value is not None:
        environment["LEAD_RETENTION_DAYS"] = value
    return subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=settings.BASE_DIR,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize("value", ["0", "-5", "abc", "1.5", "²"])
def test_an_invalid_retention_is_refused_with_a_clear_message(tmp_path, value):
    result = check(tmp_path, value)
    assert result.returncode != 0
    assert "LEAD_RETENTION_DAYS doit être un nombre entier" in result.stderr
    assert f"« {value} »" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("value", [None, "", "1", "365"])
def test_a_valid_or_missing_retention_is_accepted(tmp_path, value):
    result = check(tmp_path, value)
    assert result.returncode == 0, result.stderr
