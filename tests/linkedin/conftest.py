import pytest

from openprospect.linkedin.browser import LinkedInBrowser
from openprospect.linkedin.human import Human

# Captures keep no style: elements hidden on the real page carry data-capture-hidden.
HIDE_CAPTURED = """document.addEventListener('DOMContentLoaded', () => {
    const style = document.createElement('style');
    style.textContent = '[data-capture-hidden] { display: none !important; }';
    document.head.append(style);
});"""

PROFILE_URL = "https://www.linkedin.com/in/personne-1/"


@pytest.fixture
def browser(fake_browser, make_account):
    """A real LinkedInBrowser (with its guard) on the offline Chromium, without pauses."""
    fake_browser.page.context.add_init_script(HIDE_CAPTURED)
    human = Human(sleep=lambda seconds: None)
    return LinkedInBrowser(make_account(), fake_browser.page, human=human)


@pytest.fixture
def serve(fake_browser):
    """serve(url, source): source is a testdata name or an HTML string."""

    def serve(url: str, source: str) -> str:
        fake_browser.pages[url] = source
        return url

    return serve
