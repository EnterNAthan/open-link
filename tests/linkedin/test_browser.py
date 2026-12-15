import pytest
from playwright.sync_api import Error as PlaywrightError

from openprospect.core.contracts import BlockedError
from openprospect.linkedin.browser import BrowserError, LinkedInBrowser, _launch_error
from openprospect.linkedin.human import Human

HOME = "https://www.linkedin.com/feed/"


def test_open_loads_the_page_after_a_human_pause(fake_browser, make_account, serve):
    waits = []
    browser = LinkedInBrowser(
        make_account(), fake_browser.page, human=Human(sleep=waits.append)
    )
    serve(HOME, "<html><body><h1>Feed</h1></body></html>")
    browser.open(HOME)
    assert browser.page.url == HOME
    assert len(waits) == 1


def test_open_refuses_to_leave_linkedin(browser, fake_browser, serve):
    serve("https://example.com/", "<html></html>")
    with pytest.raises(ValueError, match="hors de LinkedIn"):
        browser.open("https://example.com/")
    with pytest.raises(ValueError):
        browser.open("https://linkedin.com.evil.example/in/x/")
    assert fake_browser.page.url == "about:blank"


def test_open_runs_the_guard(browser, serve):
    url = "https://www.linkedin.com/checkpoint/challenge/x"
    serve(url, "<html><body><h1>Verification code</h1></body></html>")
    with pytest.raises(BlockedError):
        browser.open(url)


def test_read_runs_the_guard_on_what_appeared_while_reading(browser, serve):
    serve(
        HOME,
        "<html><body><h1>Feed</h1><script>setTimeout(() => {"
        "document.body.innerHTML = '<h2>Security verification</h2>'}, 200)</script></body></html>",
    )
    browser.open(HOME)
    browser.page.wait_for_timeout(400)
    with pytest.raises(BlockedError):
        browser.read()


def test_close_runs_the_cleanup_once_asked(fake_browser, make_account):
    closed = []
    browser = LinkedInBrowser(make_account(), fake_browser.page, on_close=lambda: closed.append(1))
    browser.close()
    assert closed == [1]


@pytest.mark.parametrize(
    "message",
    [
        "BrowserType.launch_persistent_context: Target page, context or browser has been closed",
        "Failed to create a ProcessSingleton for your profile directory",
        "The profile appears to be in use by another Chromium process",
    ],
)
def test_a_profile_already_in_use_gets_a_clear_message(message, tmp_path):
    error = _launch_error(PlaywrightError(message), tmp_path)
    assert isinstance(error, BrowserError)
    assert "déjà utilisé" in str(error)
    assert str(tmp_path) in str(error)


def test_missing_chromium_tells_how_to_install_it(tmp_path):
    error = _launch_error(PlaywrightError("Executable doesn't exist at C:\\x"), tmp_path)
    assert "playwright install chromium" in str(error)


def test_other_launch_errors_keep_their_first_line(tmp_path):
    error = _launch_error(PlaywrightError("Something odd\nCall log: ..."), tmp_path)
    assert "Something odd" in str(error)
    assert "Call log" not in str(error)
