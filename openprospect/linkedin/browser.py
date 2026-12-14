"""Persistent visible Chromium implementing contracts.Browser. Brick 02."""

from openprospect.core.contracts import Browser
from openprospect.core.models import Account


def open_browser(account: Account) -> Browser:
    """Factory used by the worker (brick 01)."""
    raise NotImplementedError("brick 02")
