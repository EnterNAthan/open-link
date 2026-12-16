"""What the invitation flow reads and clicks on a profile page.

Only three places may be clicked: the profile header (`profile.find_header`), its "More" menu and
the invitation dialog. The suggestions around the profile have "Connect" buttons too: they
are never looked at. Selectors live in `openprospect/linkedin/selectors.py` (lesson L-001).
"""

import re
import time
import unicodedata
from enum import StrEnum
from urllib.parse import unquote, urlsplit

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from openprospect.core.contracts import BlockedError, BlockReason, Browser, SkipLead
from openprospect.linkedin import selectors as sel
from openprospect.linkedin.profile import find_header

MENU_WAIT_MS = 3000  # the "More" menu opens in a few hundred ms
DIALOG_WAIT_S = 6.0  # time for LinkedIn to answer a click on "Connect"
POLL_MS = 250


class State(StrEnum):
    PENDING = "pending"  # invitation already sent
    CONNECT = "connect"  # "Connect" is in the header
    MENU = "menu"  # "Connect" is in the "More" menu, which is now open
    CONNECTED = "connected"  # nothing to click, the person is already a contact
    ABSENT = "absent"  # no way to connect from here


class HeaderNotFound(Exception):
    """The header is missing or ambiguous: the page is not what we expect, click nothing."""


def _pattern(value: str) -> re.Pattern[str]:
    return re.compile(value, re.IGNORECASE)


def _actions(scope: Locator, pattern: str) -> Locator:
    """Links and buttons of `scope` whose accessible name matches (hidden ones are ignored)."""
    name = _pattern(pattern)
    return scope.get_by_role("link", name=name).or_(scope.get_by_role("button", name=name))


def public_id_from_url(url: str) -> str:
    match = re.match(r"^/in/([^/?#]+)", urlsplit(url).path)
    return unquote(match.group(1)).lower() if match else ""


def _words(text: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return set(re.findall(r"[a-z0-9]+", plain.lower()))


def same_name(label_name: str, expected: str) -> bool:
    """True if one name holds all the words of the other (titles and suffixes are tolerated)."""
    left, right = _words(label_name), _words(expected)
    if not left or not right:
        return True
    return left <= right or right <= left


def label_name(connect: Locator) -> str:
    """The person's name in "Invite X to connect", or "" for a plain "Connect"."""
    match = _pattern(sel.INVITE_LABEL_NAME).match(connect.get_attribute("aria-label") or "")
    return (match.group("en") or match.group("fr")) if match else ""


def header(page: Page) -> Locator:
    top_card = find_header(page)
    if top_card is None:
        raise HeaderNotFound("En-tête du profil introuvable ou ambigu.")
    return top_card


def _menu_connect(page: Page) -> Locator:
    return page.locator(sel.INVITE_MENU).get_by_role(
        "menuitem", name=_pattern(sel.INVITE_CONNECT)
    )


def connect_button(page: Page, state: State) -> Locator:
    """The one button to click for this state."""
    if state is State.MENU:
        return _menu_connect(page).first
    return _actions(header(page), sel.INVITE_CONNECT).first


def read_state(browser: Browser) -> State:
    """State of the invitation, from the top card only. May open its "More" menu."""
    page = browser.page
    card = header(page)
    if _actions(card, sel.INVITE_PENDING).count():
        return State.PENDING
    connects = _actions(card, sel.INVITE_CONNECT).count()
    if connects > 1:
        raise HeaderNotFound("Plusieurs boutons « Se connecter » dans l'en-tête du profil.")
    if connects:
        return State.CONNECT
    more = _actions(card, sel.INVITE_MORE)
    if more.count():
        browser.click(more.first)
        try:
            _menu_connect(page).first.wait_for(state="visible", timeout=MENU_WAIT_MS)
        except PlaywrightTimeout:
            pass
        else:
            if _menu_connect(page).count() > 1:
                raise HeaderNotFound("Plusieurs « Se connecter » dans les menus ouverts.")
            return State.MENU
    # Someone we can follow but not connect to is not a contact. A header with only
    # "Message" is one.
    if _actions(card, sel.INVITE_FOLLOW).count():
        return State.ABSENT
    if _actions(card, sel.INVITE_MESSAGE).count():
        return State.CONNECTED
    return State.ABSENT


def is_pending(page: Page) -> bool:
    return _actions(header(page), sel.INVITE_PENDING).count() > 0


def _visible(locator: Locator) -> Locator | None:
    for item in locator.all():
        if item.is_visible():
            return item
    return None


def invite_limit_reached(page: Page) -> bool:
    alerts = page.locator(sel.INVITE_ALERTS).filter(has_text=_pattern(sel.INVITE_LIMIT_TEXT))
    return _visible(alerts) is not None


def _asks_for_email(page: Page) -> Locator | None:
    dialogs = page.locator(sel.INVITE_DIALOG)
    dialog = _visible(dialogs.filter(has=page.locator(sel.INVITE_EMAIL_FIELD)))
    return dialog or _visible(dialogs.filter(has_text=_pattern(sel.INVITE_EMAIL_TEXT)))


def finish_invitation(browser: Browser) -> None:
    """After the click on "Connect": send without a note if a dialog asks for it.

    Raises BlockedError when the weekly limit is shown, SkipLead when LinkedIn wants the
    person's email. Returns when the invitation is sent or the header shows "Pending".
    """
    page = browser.page
    deadline = time.monotonic() + DIALOG_WAIT_S
    while time.monotonic() < deadline:
        if invite_limit_reached(page):
            raise BlockedError(BlockReason.INVITE_LIMIT, "Limite d'invitations atteinte.")
        if dialog := _asks_for_email(page):
            dismiss = _visible(_actions(dialog, sel.INVITE_DISMISS))
            if dismiss:
                browser.click(dismiss)
            raise SkipLead("LinkedIn demande l'email de la personne pour l'inviter.")
        send = _visible(
            page.locator(sel.INVITE_DIALOG).get_by_role(
                "button", name=_pattern(sel.INVITE_SEND_WITHOUT_NOTE)
            )
        )
        if send:
            browser.click(send)
            return
        if is_pending(page):  # some profiles send without a dialog
            return
        page.wait_for_timeout(POLL_MS)
