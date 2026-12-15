from pathlib import Path

import pytest

from openprospect.core.contracts import BlockedError, BlockReason, SearchLimitReached
from tests.fake_browser import TESTDATA

HOME = "https://www.linkedin.com/in/someone/"
CHECKPOINT = "https://www.linkedin.com/checkpoint/challenge/abc"


def page(body: str, title: str = "LinkedIn") -> str:
    return f"<!DOCTYPE html><html><head><title>{title}</title></head><body>{body}</body></html>"


# (url, body, reason): the same block in English and in French.
BLOCKS = {
    "captcha_en_checkpoint": (CHECKPOINT, "<h1>Let's do a quick security check</h1>", "captcha"),
    "captcha_fr_checkpoint": (CHECKPOINT, "<h1>Vérification de sécurité</h1>", "captcha"),
    "captcha_fr_quick": (CHECKPOINT, "<h2>Faisons une vérification rapide</h2>", "captcha"),
    "captcha_en_frame": (
        HOME,
        '<iframe src="https://www.linkedin.com/captcha/x"></iframe>',
        "captcha",
    ),
    "captcha_en_heading": (HOME, "<h2>Security verification</h2>", "captcha"),
    "checkpoint_en_url": (CHECKPOINT, "<h1>Enter the code we sent you</h1>", "checkpoint"),
    "checkpoint_fr_url": (CHECKPOINT, "<h1>Saisissez le code</h1>", "checkpoint"),
    "checkpoint_en_text": (HOME, "<h1>Unusual activity on your account</h1>", "checkpoint"),
    "checkpoint_fr_text": (HOME, "<h1>Activité inhabituelle sur votre compte</h1>", "checkpoint"),
    "logged_out_login": (
        "https://www.linkedin.com/login",
        '<h1>Sign in</h1><input type="password">',
        "logged_out",
    ),
    "logged_out_authwall": (
        "https://www.linkedin.com/authwall?trk=x",
        "<h1>Join LinkedIn</h1>",
        "logged_out",
    ),
    "logged_out_form": (HOME, '<form><input type="password"></form>', "logged_out"),
    "logged_out_en_text": (HOME, '<div role="alert">Your session has expired</div>', "logged_out"),
    "logged_out_fr_text": (HOME, '<div role="alert">Votre session a expiré</div>', "logged_out"),
    "restricted_en": (HOME, "<h1>Your account has been restricted</h1>", "restricted"),
    "restricted_fr": (HOME, "<h1>Votre compte a été restreint</h1>", "restricted"),
    "invite_limit_en": (
        HOME,
        "<dialog open><h2>You've reached the weekly invitation limit</h2></dialog>",
        "invite_limit",
    ),
    "invite_limit_fr": (
        HOME,
        "<dialog open><h2>Limite hebdomadaire d'invitations atteinte</h2></dialog>",
        "invite_limit",
    ),
}


@pytest.mark.parametrize(("url", "body", "reason"), BLOCKS.values(), ids=BLOCKS.keys())
def test_every_block_is_detected(browser, serve, url, body, reason):
    serve(url, page(body))
    with pytest.raises(BlockedError) as raised:
        browser.open(url)
    assert raised.value.reason == BlockReason(reason)


@pytest.mark.parametrize(
    "heading",
    [
        "You've reached the monthly limit for profile searches",
        "You've reached the commercial use limit",
        "Vous avez atteint la limite mensuelle de recherches de profils",
        "Limite d'utilisation commerciale atteinte",
    ],
)
def test_monthly_search_limit_is_not_a_block(browser, serve, heading):
    serve(HOME, page(f"<h2>{heading}</h2>"))
    with pytest.raises(SearchLimitReached):
        browser.open(HOME)
    browser.account.refresh_from_db()
    assert browser.account.status == "connected"


@pytest.mark.parametrize(
    "heading",
    [
        "You're approaching the monthly limit for profile searches",
        "Vous approchez de la limite mensuelle de recherches",
    ],
)
def test_monthly_search_warning_continues_and_is_recorded(browser, serve, heading):
    serve(HOME, page(f"<h2>{heading}</h2>"))
    browser.open(HOME)  # no exception
    browser.account.refresh_from_db()
    assert browser.account.search_warning_at is not None
    assert browser.account.status == "connected"


@pytest.mark.parametrize("name", sorted(path.stem for path in Path(TESTDATA).glob("*.html")))
def test_no_block_on_recorded_pages(browser, serve, name):
    serve(HOME, name)
    browser.open(HOME)
    browser.account.refresh_from_db()
    assert browser.account.search_warning_at is None


def test_captcha_word_in_a_profile_summary_is_not_a_block(browser, serve):
    body = (
        "<main><h2>Jane Doe</h2><p>Expert captcha, security verification et "
        "account has been restricted : mon sujet de thèse.</p>"
        '<span data-testid="expandable-text-box">Je résous des captcha.</span></main>'
    )
    serve(HOME, page(body, title="Jane Doe | LinkedIn"))
    browser.open(HOME)


def test_profile_named_login_is_not_the_login_page(browser, serve):
    url = "https://www.linkedin.com/in/login-guru/"
    serve(url, page("<main><h2>Guru</h2></main>"))
    browser.open(url)


def test_guard_ignores_pages_outside_linkedin(browser, fake_browser):
    fake_browser.page.goto("about:blank")
    browser.check()


def test_guard_runs_after_a_click(browser, serve):
    serve(
        HOME,
        page(
            "<button onclick=\"document.body.innerHTML="
            "'<h1>Security verification</h1>'\">Go</button>"
        ),
    )
    browser.open(HOME)
    with pytest.raises(BlockedError) as raised:
        browser.click(browser.page.get_by_role("button", name="Go"))
    assert raised.value.reason == BlockReason.CAPTCHA
