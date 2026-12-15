"""Persistent visible Chromium implementing contracts.Browser. Brick 02.

Standard Playwright launch: no fingerprint change, no custom user-agent, no proxy.
"""

from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from django.conf import settings
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page, Playwright, sync_playwright

from openprospect.core.contracts import Browser
from openprospect.core.models import Account
from openprospect.linkedin import guard
from openprospect.linkedin.human import Human
from openprospect.linkedin.urls import is_linkedin_url

ACTION_TIMEOUT_MS = 30_000
NAVIGATION_TIMEOUT_MS = 45_000
LOAD_TIMEOUT_MS = 15_000

# Playwright's messages when Chromium cannot take the profile directory.
_BUSY_MARKERS = ("processsingleton", "singletonlock", "in use", "has been closed")


class BrowserError(RuntimeError):
    """Chromium cannot be started. The message is meant for the user."""


class LinkedInBrowser:
    """contracts.Browser over a Playwright page. Every navigation and click is guarded."""

    def __init__(
        self,
        account: Account,
        page: Page,
        human: Human | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self.account = account
        self.page = page
        self.human = human or Human()
        self._on_close = on_close

    def open(self, url: str) -> None:
        if not is_linkedin_url(url):
            raise ValueError(f"Navigation refusée hors de LinkedIn : {url}")
        self.human.pause()
        self.page.goto(url, wait_until="domcontentloaded")
        with suppress(PlaywrightError):  # LinkedIn keeps loading: the guard reads what is there
            self.page.wait_for_load_state("load", timeout=LOAD_TIMEOUT_MS)
        self.check()

    def read(self) -> None:
        self.human.read(self.page)
        self.check()

    def click(self, locator: Locator) -> None:
        self.human.pause()
        locator.click()
        self.check()

    def check(self) -> None:
        guard.check(self.page, self.account)

    def close(self) -> None:
        if self._on_close:
            self._on_close()


def _launch_error(error: PlaywrightError, profile_dir: Path) -> BrowserError:
    message = str(error)
    lowered = message.lower()
    if "executable doesn't exist" in lowered:
        return BrowserError(
            "Chromium n'est pas installé : lancez « python -m playwright install chromium »."
        )
    if any(marker in lowered for marker in _BUSY_MARKERS):
        return BrowserError(
            f"Le profil navigateur ({profile_dir}) est déjà utilisé par un autre processus "
            "(autre worker, capture_page, fenêtre Chromium ouverte). Fermez-le puis réessayez."
        )
    return BrowserError(f"Chromium ne démarre pas : {message.splitlines()[0]}")


def open_browser(account: Account) -> Browser:
    """Factory used by the worker (brick 01)."""
    profile_dir = settings.DATA_DIR / account.browser_profile_dir
    profile_dir.mkdir(parents=True, exist_ok=True)
    playwright: Playwright = sync_playwright().start()
    try:
        context = playwright.chromium.launch_persistent_context(
            str(profile_dir), headless=False, no_viewport=True
        )
    except PlaywrightError as error:
        playwright.stop()
        raise _launch_error(error, profile_dir) from error
    context.set_default_timeout(ACTION_TIMEOUT_MS)
    context.set_default_navigation_timeout(NAVIGATION_TIMEOUT_MS)
    page = context.pages[0] if context.pages else context.new_page()

    def close() -> None:
        # Each step on its own: the user may already have closed the window.
        with suppress(PlaywrightError):
            context.close()
        with suppress(PlaywrightError):
            playwright.stop()

    return LinkedInBrowser(account, page, on_close=close)
