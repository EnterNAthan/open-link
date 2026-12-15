"""Detects every page where LinkedIn asks for a human. Never clicks, never solves anything.

Called after each navigation and each click. Order: URL, then structure, then the texts of
titles, headings, alerts and open dialogs (see selectors.GUARD_*).
"""

import re
from urllib.parse import urlsplit

from playwright.sync_api import Page

from openprospect.core.contracts import BlockedError, BlockReason, SearchLimitReached
from openprospect.core.models import Account
from openprospect.core.services import mark_search_warning
from openprospect.linkedin import selectors as sel
from openprospect.linkedin.urls import is_linkedin_url

# Short texts of what is visible in the areas where a block message appears.
_VISIBLE_TEXTS_JS = """(selector) => {
    const texts = [document.title];
    for (const element of document.querySelectorAll(selector)) {
        if (element.checkVisibility({checkVisibilityCSS: true})) {
            texts.push(element.innerText || element.textContent || '');
        }
    }
    return texts;
}"""

# Block reasons found by text (captcha is handled before), most specific first.
_TEXT_REASONS = (
    (BlockReason.RESTRICTED, sel.GUARD_TEXT_RESTRICTED),
    (BlockReason.INVITE_LIMIT, sel.GUARD_TEXT_INVITE_LIMIT),
    (BlockReason.LOGGED_OUT, sel.GUARD_TEXT_LOGGED_OUT),
    (BlockReason.CHECKPOINT, sel.GUARD_TEXT_CHECKPOINT),
)


def _find(patterns: tuple[str, ...], text: str) -> str:
    """The matching words, or an empty string."""
    for pattern in patterns:
        if match := re.search(pattern, text, re.IGNORECASE):
            return " ".join(match.group(0).split())[:80]
    return ""


def _visible(page: Page, selector: str) -> bool:
    return page.locator(selector).first.is_visible()


def check(page: Page, account: Account) -> None:
    """Raises BlockedError or SearchLimitReached. Returns if the page is usable."""
    url = page.url
    if not is_linkedin_url(url):  # about:blank before the first navigation
        return
    path = urlsplit(url).path
    text = "\n".join(page.evaluate(_VISIBLE_TEXTS_JS, sel.GUARD_TEXT_AREAS)).replace("’", "'")

    captcha = _visible(page, sel.GUARD_CAPTCHA_ELEMENT) or _find(sel.GUARD_TEXT_CAPTCHA, text)
    if path.startswith(sel.GUARD_URL_CHECKPOINT):
        reason = BlockReason.CAPTCHA if captcha else BlockReason.CHECKPOINT
        raise BlockedError(reason, path)
    if captcha:
        raise BlockedError(BlockReason.CAPTCHA, "Vérification de sécurité affichée.")
    if path.startswith(sel.GUARD_URL_LOGGED_OUT) or _visible(page, sel.GUARD_LOGIN_FORM):
        raise BlockedError(BlockReason.LOGGED_OUT, "Page de connexion affichée.")
    for reason, patterns in _TEXT_REASONS:
        if found := _find(patterns, text):
            raise BlockedError(reason, found)

    if _find(sel.GUARD_TEXT_SEARCH_LIMIT, text):
        raise SearchLimitReached
    if _find(sel.GUARD_TEXT_SEARCH_WARNING, text):
        mark_search_warning(account)
