"""Settings for the test suite: DRY_RUN forced, no real data directory, no API key."""

import os
import tempfile

os.environ["APP_SECRET"] = "test-secret-not-used-anywhere-else"
os.environ["DRY_RUN"] = "true"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="openprospect-tests-")
# Sync Playwright runs an asyncio loop in the test thread (lesson L-005).
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

from config.settings import *  # noqa: E402,F403
