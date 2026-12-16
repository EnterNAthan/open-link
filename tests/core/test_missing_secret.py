"""Without APP_SECRET, every command says what to do, never a traceback or a Django internal."""

import os
import subprocess
import sys

import pytest
from django.conf import settings

COMMANDS = [
    [],
    ["help", "migrate"],
    ["migrate"],
    ["check"],
    ["runserver", "--noreload"],
    ["run_worker"],
    ["capture_page", "profile_connect"],
    ["seed"],
    ["shell", "-c", "1"],
]


@pytest.mark.parametrize("command", COMMANDS, ids=lambda c: " ".join(c) or "(none)")
def test_a_missing_secret_is_explained(command):
    # An empty value wins over a .env file: the test does not depend on the developer's setup.
    # The real settings, not config.test_settings, which sets a secret of its own.
    environment = {**os.environ, "APP_SECRET": "", "DJANGO_SETTINGS_MODULE": "config.settings"}
    result = subprocess.run(
        [sys.executable, "manage.py", *command],
        cwd=settings.BASE_DIR,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode != 0
    assert "APP_SECRET est absent" in result.stderr
    assert "secrets.token_urlsafe" in result.stderr  # the command to run is given
    assert "Traceback" not in result.stderr
    assert "aren't loaded" not in result.stderr
