"""Reads a LinkedIn profile page into ProfileData. Brick 02.

The page is read in the browser (visible elements only), then interpreted here. A missing
field is an empty string. A missing name means this is not the page we expected.
"""

import re
from datetime import UTC, datetime

from playwright.sync_api import Locator, Page

from openprospect.core.contracts import Experience, Position, ProfileData
from openprospect.linkedin import selectors as sel
from openprospect.linkedin.urls import company_url

# Top card: paragraphs before the "Contact info" link, with the visible state of the buttons.
# About and Experience are the cards with that visible title.
# Experience: for each entry (split by separators), its company links and their paragraphs.
_READ_JS = """([card, s]) => {
    const visible = (el) => el.checkVisibility({checkVisibilityCSS: true});
    const text = (el) => (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
    const matches = (value, pattern) => new RegExp(pattern, 'i').test(value);
    const result = {name: '', paragraphs: [], buttons: [], about: '', entries: []};

    const cardTitled = (pattern) => [...document.querySelectorAll(s.cardTitle)]
        .find((title) => visible(title) && matches(text(title), pattern))?.closest('section');

    const name = [...card.querySelectorAll(s.name)].find(visible);
    result.name = name ? text(name) : '';
    const contact = [...card.querySelectorAll(s.link)]
        .find((a) => visible(a) && matches(text(a), s.contactInfo));
    for (const p of card.querySelectorAll(s.paragraph)) {
        // The paragraph holding the contact link ends the header.
        const before = !contact
            || (!p.contains(contact)
                && (contact.compareDocumentPosition(p) & Node.DOCUMENT_POSITION_PRECEDING));
        if (visible(p) && before) result.paragraphs.push(text(p));
    }
    for (const el of card.querySelectorAll(s.actions)) {
        if (visible(el)) result.buttons.push(text(el) || el.getAttribute('aria-label') || '');
    }

    const aboutCard = cardTitled(s.aboutTitle);
    const about = aboutCard && [...aboutCard.querySelectorAll(s.aboutText)].find(visible);
    if (about) {
        const copy = about.cloneNode(true);
        copy.querySelectorAll(s.expander).forEach((button) => button.remove());
        result.about = text(copy);
    }

    const experience = cardTitled(s.experienceTitle);
    if (experience) {
        let entry = [];
        result.entries.push(entry);
        for (const el of experience.querySelectorAll(s.separator + ', ' + s.companyLink)) {
            if (el.matches(s.separator)) {
                entry = [];
                result.entries.push(entry);
            } else if (visible(el)) {
                const paragraphs = [...el.querySelectorAll(s.paragraph)].map(text).filter(Boolean);
                if (paragraphs.length) {
                    entry.push({href: el.getAttribute('href') || '', paragraphs});
                }
            }
        }
    }
    return result;
}"""

_SELECTORS = {
    "name": sel.PROFILE_NAME,
    "link": sel.PROFILE_LINK,
    "paragraph": sel.PROFILE_PARAGRAPH,
    "contactInfo": sel.PROFILE_CONTACT_INFO,
    "actions": sel.PROFILE_ACTIONS,
    "cardTitle": sel.PROFILE_CARD_TITLE,
    "aboutTitle": sel.PROFILE_ABOUT_TITLE,
    "aboutText": sel.PROFILE_ABOUT_TEXT,
    "expander": sel.PROFILE_EXPANDER,
    "experienceTitle": sel.PROFILE_EXPERIENCE_TITLE,
    "separator": sel.PROFILE_SEPARATOR,
    "companyLink": sel.PROFILE_COMPANY_LINK,
}

_SEPARATOR_ONLY = re.compile(r"^[·•\s]*$")


class ProfileParseError(Exception):
    """The page is not a profile page we can read (no name)."""


def top_cards(page: Page) -> Locator:
    """Cards that look like the profile header: a title, the contact link, no card inside."""
    contact = page.locator(sel.PROFILE_LINK).filter(
        has_text=re.compile(sel.PROFILE_CONTACT_INFO, re.IGNORECASE)
    )
    return (
        page.locator(sel.PROFILE_CARD)
        .filter(has=contact)
        .filter(has=page.locator(sel.PROFILE_NAME))
        .filter(has_not=page.locator("section"))
    )


def find_header(page: Page) -> Locator | None:
    """The header of the open profile. None if it is missing or if there is any doubt.

    The invitation flow only clicks inside it: several candidates, or several people named in
    the same card, must never be settled by taking the first one.
    """
    cards = top_cards(page)
    if cards.count() != 1:
        return None
    names = cards.locator(sel.PROFILE_NAME).filter(visible=True)
    return cards if names.count() == 1 else None


def _search(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def _connection(degree: str, buttons: list[str]) -> str:
    if any(_search(sel.PROFILE_PENDING, label) for label in buttons):
        return "pending"
    if _search(sel.PROFILE_DEGREE_CONNECTED, degree):
        return "connected"
    if degree or any(_search(sel.PROFILE_CONNECT, label) for label in buttons):
        return "none"
    return "unknown"


def _header(paragraphs: list[str]) -> tuple[str, str, str]:
    """(degree, headline, location). The headline follows the degree, the location ends."""
    texts = [p for p in paragraphs if not _SEPARATOR_ONLY.match(p)]
    degree_at = next((i for i, p in enumerate(texts) if _search(sel.PROFILE_DEGREE, p)), None)
    degree = texts[degree_at] if degree_at is not None else ""
    after = texts[degree_at + 1 :] if degree_at is not None else texts
    return degree, (after[0] if after else ""), (after[-1] if len(after) > 1 else "")


def _period(paragraphs: list[str], start: int) -> str:
    """The dates, without the duration after the dot: 'Jan 2020 - Present'."""
    for paragraph in paragraphs[start:]:
        if _search(sel.PROFILE_PERIOD, paragraph):
            return paragraph.split("·")[0].strip()
    return ""


def _experiences(entries: list[list[dict]]) -> list[tuple[Experience, str]]:
    """(experience, company URL), most recent first.

    An entry with one company link is one role: title, "Company · type", dates. An entry with
    several is a company followed by its roles: the first link holds the company name.
    """
    found = []
    for links in entries:
        if len(links) == 1:
            paragraphs = links[0]["paragraphs"]
            title = paragraphs[0]
            company = paragraphs[1].split("·")[0].strip() if len(paragraphs) > 1 else ""
            roles = [(title, company, _period(paragraphs, 2), links[0]["href"])]
        else:
            company = links[0]["paragraphs"][0] if links else ""
            roles = [
                (link["paragraphs"][0], company, _period(link["paragraphs"], 1), link["href"])
                for link in links[1:]
            ]
        for title, company_name, period, href in roles:
            experience = Experience(title=title, company=company_name, period=period)
            found.append((experience, company_url(href)))
    return found


def _current_position(found: list[tuple[Experience, str]]) -> Position:
    """The latest experience, unless its dates say it is over: then nobody knows."""
    if not found:
        return Position()
    experience, url = found[0]
    if experience.period and not _search(sel.PROFILE_PERIOD_ONGOING, experience.period):
        return Position()
    since = re.split(r"\s[-–—]\s", experience.period)[0].strip()
    return Position(
        title=experience.title, company=experience.company, company_url=url, since=since
    )


def parse_profile(page: Page) -> ProfileData:
    """Raises ProfileParseError if the header or the name is not on the page."""
    header = find_header(page)
    read = page.evaluate(_READ_JS, [header.element_handle(), _SELECTORS]) if header else None
    if not read or not read["name"]:
        raise ProfileParseError("Nom introuvable : ce n'est pas la page d'un profil.")
    degree, headline, location = _header(read["paragraphs"])
    found = _experiences([entry for entry in read["entries"] if entry])
    return ProfileData(
        full_name=read["name"],
        headline=headline,
        location=location,
        about=read["about"],
        current_position=_current_position(found),
        experiences=[experience for experience, _ in found],
        connection=_connection(degree, read["buttons"]),
        extracted_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
