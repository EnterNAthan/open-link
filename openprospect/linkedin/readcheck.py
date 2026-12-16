"""Notices when LinkedIn changed a page: an element missing several times in a row.

One missing element is normal (a profile may have no experience). The same element missing
`threshold` times in a row means the page changed: the account is blocked with the capture to
redo, instead of going on with empty data. A successful read resets the counter.

Call `seen` outside any transaction: the BlockedError would roll the counter back.
"""

from dataclasses import dataclass
from urllib.parse import urlsplit

from playwright.sync_api import Page

from openprospect.core.contracts import BlockedError, BlockReason
from openprospect.core.models import Account, Setting


@dataclass(frozen=True)
class Element:
    label: str  # shown to the user, in French
    unit: str  # what is counted: "3 profils de suite"
    capture: str  # the testdata/linkedin page to capture again
    threshold: int = 3


ELEMENTS: dict[str, Element] = {
    "profile_experience": Element("Expériences illisibles", "profils", "profile_connect"),
    "profile_headline": Element("Titre du profil illisible", "profils", "profile_connect"),
    "search_page": Element("Page de recherche illisible", "pages", "search_results"),
    "connections": Element("Liste des relations illisible", "pages", "connections"),
    "company_search": Element(
        "Recherche dans l'entreprise illisible", "entreprises", "company_people"
    ),
}

# Where each kind of page lives. A page elsewhere may be a warning we do not know.
LANDINGS: dict[str, tuple[str, ...]] = {
    "profile": ("/in/",),
    "search": ("/search/results/people",),
    "company": ("/company/", "/school/"),
    "connections": ("/mynetwork/",),
}


def _key(account: Account, element: str) -> str:
    return f"read_misses:{account.pk}:{element}"


def seen(account: Account, element: str, ok: bool) -> None:
    """Record one read. Raises BlockedError(PAGE_CHANGED) at the threshold of misses in a row."""
    spec = ELEMENTS[element]
    key = _key(account, element)
    if ok:
        Setting.objects.filter(key=key).exclude(value="0").update(value="0")
        return
    setting, _ = Setting.objects.get_or_create(key=key, defaults={"value": "0"})
    misses = int(setting.value or 0) + 1
    if misses < spec.threshold:
        Setting.objects.filter(pk=setting.pk).update(value=str(misses))
        return
    Setting.objects.filter(pk=setting.pk).update(value="0")
    raise BlockedError(
        BlockReason.PAGE_CHANGED,
        f"{spec.label} sur {misses} {spec.unit} de suite. "
        f"LinkedIn a peut-être changé cette page. Capture à refaire : `{spec.capture}`.",
    )


def check_landing(page: Page, kind: str) -> None:
    """Right after `open`: the page must be of the kind asked for, else block at once."""
    path = urlsplit(page.url).path
    if not path.startswith(LANDINGS[kind]):
        raise BlockedError(
            BlockReason.PAGE_CHANGED,
            f"Adresse inattendue : {path or '/'}. "
            "LinkedIn affiche peut-être un avertissement inconnu : regardez le navigateur.",
        )
