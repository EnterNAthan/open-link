"""Reading LinkedIn "People" result pages. Selectors live in linkedin/selectors.py (L-001)."""

import re
from urllib.parse import quote, unquote, urlsplit

from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from openprospect.core.contracts import SearchCard
from openprospect.linkedin import selectors

# How long a page may take to show either results or the empty state.
READY_TIMEOUT_MS = 10_000
# From this many cards, a page without a single headline is not a page of private profiles.
MIN_CARDS_FOR_HEADLINES = 3

_PROFILE_PATH = re.compile(r"^/in/([^/]+)/?$")
_EMPTY = re.compile(selectors.SEARCH_EMPTY_TEXT, re.IGNORECASE)
_ANONYMOUS = re.compile(rf"^(?:{selectors.SEARCH_ANONYMOUS_NAME})$", re.IGNORECASE)
_ANONYMOUS_TEXT = re.compile(selectors.SEARCH_ANONYMOUS_NAME, re.IGNORECASE)

# The first paragraph holds the name, the next two the headline and the location. The profile
# link is the name itself, or the link around the whole card.
_READ_CARDS = """(cards, nameSelector) => cards.map((card) => {
    const [first, headline, location] = card.querySelectorAll('p');
    const text = (element) => (element ? element.innerText : '');
    const name = first && [...first.querySelectorAll(nameSelector)].find((e) => text(e).trim());
    const link = name && name.closest('a');
    return {
        href: link ? link.getAttribute('href') : null,
        name: text(name),
        headline: text(headline),
        location: text(location),
    };
})"""


class UnreadablePage(Exception):
    """The page shows neither results nor the empty state: LinkedIn changed, or we are lost."""


def _clean(text: str) -> str:
    return " ".join(text.split())


def public_id_of(href: str | None) -> str | None:
    """The decoded `/in/<id>` of a profile link, without parameters. None for any other link.

    Decoded because the profile pages and the invitation check compare decoded identifiers.
    """
    if not href:
        return None
    parts = urlsplit(href)
    if parts.netloc not in ("", "www.linkedin.com"):
        return None
    match = _PROFILE_PATH.match(parts.path)
    return unquote(match.group(1)) if match else None


def wait_for_results(page: Page) -> None:
    """Wait for the cards or the empty state. A timeout is not an error: the caller decides."""
    ready = f"{selectors.SEARCH_CARD}, {selectors.SEARCH_EMPTY_TITLE}"
    try:
        page.wait_for_selector(ready, timeout=READY_TIMEOUT_MS)
    except PlaywrightTimeout:
        pass


def result_count(page: Page) -> int:
    """Cards on the page, anonymous ones included."""
    return page.locator(selectors.SEARCH_CARD).count()


def is_empty_search(page: Page) -> bool:
    """True when LinkedIn says "no results"."""
    titles = page.locator(selectors.SEARCH_EMPTY_TITLE).all_inner_texts()
    return any(_EMPTY.search(title) for title in titles)


def unreadable_reason(page: Page, cards: list[SearchCard]) -> str:
    """Why the cards cannot be trusted ("" if they can): LinkedIn probably changed the page.

    Cards are on the page but no name could be read, or several were read without a single
    headline. A page of anonymous members only is normal.
    """
    if result_count(page) == 0:
        return ""
    if not cards:
        anonymous = page.locator(selectors.SEARCH_CARD).filter(has_text=_ANONYMOUS_TEXT)
        return "" if anonymous.count() else "Des résultats sont affichés, mais aucun nom lisible."
    if len(cards) >= MIN_CARDS_FOR_HEADLINES and not any(card.headline for card in cards):
        return "Des noms sont lus, mais aucun titre."
    return ""


def parse_search(page: Page) -> list[SearchCard]:
    """Visible people of the page. Anonymous cards are left out: there is no profile to open."""
    raw = page.eval_on_selector_all(
        selectors.SEARCH_CARD, _READ_CARDS, selectors.SEARCH_CARD_NAME
    )
    cards = []
    for item in raw:
        public_id = public_id_of(item["href"])
        name = _clean(item["name"])
        if public_id is None or not name or _ANONYMOUS.match(name):
            continue
        cards.append(
            SearchCard(
                full_name=name,
                headline=_clean(item["headline"]),
                location=_clean(item["location"]),
                profile_url=f"https://www.linkedin.com/in/{quote(public_id, safe='')}/",
            )
        )
    return cards
