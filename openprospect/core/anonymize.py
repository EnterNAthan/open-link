"""Anonymize a captured LinkedIn page before anything is written to disk.

Allow-list approach: a text or label that is not a known interface string is replaced.
"""

import html
import re
from collections.abc import Iterable
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlsplit

# Removed together with their content.
_DROP_CONTENT = {"script", "code", "style", "iframe", "noscript", "template", "object", "textarea"}
# Removed, no content.
_DROP_VOID = {"link", "meta", "base", "source", "embed"}
_VOID = {"area", "br", "col", "hr", "img", "input", "track", "wbr"} | _DROP_VOID

_TEXT_ATTRS = {
    "aria-label", "aria-description", "aria-roledescription", "aria-valuetext",
    "title", "alt", "placeholder",
}
_PLAIN_ATTRS = {
    "class", "role", "id", "for", "type", "name", "tabindex", "lang", "dir",
    "disabled", "hidden", "open", "checked", "selected",
}
_TOKEN = re.compile(r"[A-Za-z0-9_\-.: ]{0,200}")
_DATA_TOKEN = re.compile(r"[A-Za-z0-9_\-.:]{0,80}")

_LABELS = """
se connecter|connect|plus|more|message|envoyer un message|suivre|follow|suivi|following
en attente|pending|ajouter une note|add a note|envoyer sans note|send without a note
envoyer|send|annuler|cancel|fermer|dismiss|close|ignorer|ignore|retirer|withdraw
retirer la relation|remove connection|plus d'actions|more actions
personnes|people|entreprises|companies|accueil|home|mon réseau|my network|emplois|jobs
messagerie|messaging|notifications|recherche|rechercher|search|vous|you
infos|à propos|about|expérience|experience|formation|education|activité|activity
compétences|skills|coordonnées|contact info|relations|connections
utilisateur linkedin|linkedin member|aucun résultat|aucun résultat trouvé|no results found
suivant|next|précédent|previous|voir plus|see more|…voir plus|…see more
afficher tous les filtres|all filters|linkedin
enregistrer au format pdf|save to pdf|signaler/bloquer|report / block
personnes que vous pourriez connaître|people you may know
plus de profils pour vous|more profiles for you
"""
LABELS = {label for line in _LABELS.strip().splitlines() for label in line.split("|")}

_NUMBER = r"[\d \u00a0\u202f.,]+\s?[km]?\+?"
# Interface strings carrying only counts or connection degrees.
_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"[^\w]+",
        r"(?:• ?|· ?)?(?:1er|2e|3e(?: et \+)?|1st|2nd|3rd\+?)",
        rf"(?:environ |about )?{_NUMBER} (?:résultats?|results?)",
        rf"(?:plus de )?{_NUMBER}(?: ?- ?{_NUMBER})? "
        r"(?:employés|employees|membres associés|associated members|abonnés|followers|"
        r"relations|connections)",
    )
]

# Interface strings containing a person's name: the name is captured and replaced.
_NAME_TEMPLATES = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"(Inviter )(.+?)( à rejoindre votre réseau)",
        r"(Invite )(.+?)( to connect)",
        r"(Envoyer un message à )(.+)()",
        r"(Message )(.+)()",
        r"(Suivre )(.+)()",
        r"(Follow )(.+)()",
        r"(Plus d['’]actions (?:pour|concernant) )(.+)()",
        r"(More actions for )(.+)()",
        r"(En attente, cliquer? pour retirer l['’]invitation envoyée à )(.+)()",
        r"(Pending, click to withdraw invitation sent to )(.+)()",
        r"(Voir le profil de )(.+)()",
        r"(View )(.+?)(['’]s profile)",
        r"((?:\(\d+\) )?)(.+?)( \| LinkedIn)",
    )
]

# Elements whose texts are reported to the user after a capture.
_CONTROL_ROLES = {"button", "menu", "menuitem", "menuitemcheckbox", "menuitemradio", "tab"}


@dataclass(frozen=True)
class Anonymized:
    """replaced and locked hold original texts: show them, never write them to disk."""

    html: str
    kept: list[str]  # button, menu and aria-label texts left as they were
    replaced: dict[str, str]  # original -> replacement
    locked: set[str]  # replaced texts holding a typed name: they cannot be kept


_STATIC_SEGMENTS = {
    "in", "company", "search", "results", "people", "companies", "mynetwork",
    "invite-connect", "connections", "feed", "messaging", "jobs", "notifications", "about",
}


def _normalize(text: str) -> str:
    return " ".join(text.split()).replace("’", "'")


def _is_label(text: str) -> bool:
    normalized = _normalize(text)
    return normalized.casefold() in LABELS or any(p.fullmatch(normalized) for p in _PATTERNS)


class _Fakes:
    """Stable fake values: the same original always gives the same replacement."""

    def __init__(self) -> None:
        self.values: dict[str, dict[str, str]] = {}

    def get(self, category: str, original: str, pattern: str) -> str:
        table = self.values.setdefault(category, {})
        key = _normalize(original).casefold()
        if key not in table:
            table[key] = pattern.format(len(table) + 1)
        return table[key]

    def find(self, category: str, original: str) -> str | None:
        return self.values.get(category, {}).get(_normalize(original).casefold())


class Anonymizer:
    def __init__(self, names: list[str], keep: Iterable[str] = ()) -> None:
        self.fakes = _Fakes()
        self.labels: dict[str, str] = {}  # control text -> what is written
        self.user_terms: dict[str, str] = {}  # term typed by the user -> replacement
        for name in filter(None, (n.strip() for n in names)):
            fake = self._name(name)
            self.user_terms[name] = fake
            for part in name.split():
                if len(part) >= 3:
                    self.user_terms.setdefault(part, "Fictif")
        self.keep = {
            _normalize(k).casefold() for k in keep if not self.has_user_name(k)
        }

    def has_user_name(self, value: str) -> bool:
        return any(
            re.search(rf"(?<![^\W_]){re.escape(t)}(?![^\W_])", value, re.IGNORECASE)
            for t in self.user_terms
        )

    def is_label(self, value: str) -> bool:
        return _is_label(value) or _normalize(value).casefold() in self.keep

    def report(self, original: str, written: str) -> None:
        if any(char.isalpha() for char in original):
            self.labels.setdefault(original.strip(), written.strip())

    def _name(self, original: str) -> str:
        return self.fakes.get("name", original, "Personne {}")

    def collect(self, value: str) -> None:
        """First pass: learn names before rewriting anything."""
        value = value.strip()
        if self.is_label(value):
            return
        for template in _NAME_TEMPLATES:
            match = template.fullmatch(value)
            if match and not self.is_label(match[2]):
                self._name(match[2])
                return

    def collect_url(self, value: str) -> None:
        match = re.search(r"/(in|company)/([^/?#]+)", value)
        if match:
            self._slug(match[1], match[2])

    def _slug(self, kind: str, slug: str) -> str:
        pattern = "personne-{}" if kind == "in" else "entreprise-{}"
        return self.fakes.get(kind, slug, pattern)

    def text(self, value: str) -> str:
        core = value.strip()
        if not core or self.is_label(core):
            return value
        return value.replace(core, self._replace(core))

    def _replace(self, core: str) -> str:
        if name := self.fakes.find("name", core):
            return name
        for template in _NAME_TEMPLATES:
            if match := template.fullmatch(core):
                name = match[2] if self.is_label(match[2]) else self._name(match[2])
                return f"{match[1]}{name}{match[3]}"
        return self.fakes.get("text", core, "Texte fictif {}")

    def url(self, value: str) -> str:
        parts = urlsplit(value.strip())
        host = parts.hostname or ""
        if host and host != "linkedin.com" and not host.endswith(".linkedin.com"):
            return "#"
        if parts.scheme not in ("", "http", "https"):
            return "#"
        segments = [s for s in parts.path.split("/") if s]
        if len(segments) >= 2 and segments[0] in ("in", "company"):
            tail = [s for s in segments[2:] if s in _STATIC_SEGMENTS]
            path = [segments[0], self._slug(segments[0], segments[1]), *tail]
        elif segments and all(s in _STATIC_SEGMENTS for s in segments):
            path = segments
        else:
            return "#"
        return f"/{'/'.join(path)}/"

    def token(self, value: str) -> str:
        """Technical attribute value: keep it, minus identifiers and known personal data."""
        # First, and even glued to other words: LinkedIn builds ids such as "cardsjane-doe-1a2b".
        # Short or single-word company slugs are left out: they match ordinary words.
        people = self.fakes.values.get("in", {})
        companies = self.fakes.values.get("company", {})
        slugs = {s: f for s, f in companies.items() if "-" in s}
        slugs |= {s: f for s, f in people.items() if "-" in s or len(s) >= 6}
        for slug in sorted(slugs, key=len, reverse=True):
            value = re.sub(re.escape(slug), slugs[slug], value, flags=re.IGNORECASE)
        value = re.sub(
            r"urn:li:[\w:\-(),.]+",
            lambda m: self.fakes.get("urn", m[0], "urn:li:fictif:{}"),
            value,
        )
        value = re.sub(
            r"ACoA[\w\-]+", lambda m: self.fakes.get("member", m[0], "membre-fictif-{}"), value
        )
        value = re.sub(r"\d{6,}", lambda m: self.fakes.get("number", m[0], "0000{}"), value)
        known = dict(self.user_terms)
        known |= self.fakes.values.get("in", {})
        known |= self.fakes.values.get("company", {})
        for original in sorted(known, key=len, reverse=True):
            value = re.sub(
                rf"(?<![^\W_]){re.escape(original)}(?![^\W_])",
                known[original],
                value,
                flags=re.IGNORECASE,
            )
        return value

    def attribute(self, name: str, value: str | None) -> str | None:
        """Return the new value, or None to drop the attribute."""
        value = value or ""
        if name in _TEXT_ATTRS:
            return self.text(value)
        if name == "href":
            return self.url(value)
        if name.startswith("data-"):
            cleaned = self.token(value)
            return cleaned if _DATA_TOKEN.fullmatch(cleaned) else None
        if name == "class":
            return self.token(value)
        if name in _PLAIN_ATTRS or name.startswith("aria-"):
            cleaned = self.token(value)
            return cleaned if _TOKEN.fullmatch(cleaned) else None
        return None


class _Collector(HTMLParser):
    def __init__(self, anonymizer: Anonymizer) -> None:
        super().__init__()
        self.anonymizer = anonymizer

    def handle_starttag(self, tag, attrs) -> None:
        for name, value in attrs:
            if name in _TEXT_ATTRS and value:
                self.anonymizer.collect(value)
            elif name == "href" and value:
                self.anonymizer.collect_url(value)

    def handle_data(self, data) -> None:
        if self.lasttag not in _DROP_CONTENT:
            self.anonymizer.collect(data)


class _Writer(HTMLParser):
    def __init__(self, anonymizer: Anonymizer) -> None:
        super().__init__()
        self.anonymizer = anonymizer
        self.out: list[str] = []
        self.dropped: list[str] = []  # open tags whose content is being removed
        self.open: list[tuple[str, bool]] = []  # (tag, is a button or a menu)

    def _start(self, tag, attrs, self_closing: bool) -> None:
        if self.dropped:
            if tag == self.dropped[-1] and not self_closing:
                self.dropped.append(tag)
            return
        if tag in _DROP_CONTENT:
            if not self_closing:
                self.dropped.append(tag)
            return
        hidden = tag == "input" and (dict(attrs).get("type") or "").lower() == "hidden"
        if tag in _DROP_VOID or hidden:
            return
        if tag not in _VOID and not self_closing:
            control = tag in ("button", "menu") or dict(attrs).get("role") in _CONTROL_ROLES
            self.open.append((tag, control))
        rendered = [tag]
        for name, value in attrs:
            new = self.anonymizer.attribute(name, value)
            if name == "aria-label" and value:
                self.anonymizer.report(value, new)
            if new is not None:
                rendered.append(f'{name}="{html.escape(new)}"')
        self.out.append(f"<{' '.join(rendered)}>")
        if self_closing and tag not in _VOID:
            self.out.append(f"</{tag}>")

    def handle_starttag(self, tag, attrs) -> None:
        self._start(tag, attrs, self_closing=False)

    def handle_startendtag(self, tag, attrs) -> None:
        self._start(tag, attrs, self_closing=True)

    def handle_endtag(self, tag) -> None:
        if self.dropped:
            if tag == self.dropped[-1]:
                self.dropped.pop()
            return
        for index in range(len(self.open) - 1, -1, -1):
            if self.open[index][0] == tag:
                del self.open[index:]
                break
        if tag not in _VOID and tag not in _DROP_CONTENT:
            self.out.append(f"</{tag}>")

    def handle_data(self, data) -> None:
        if not self.dropped:
            written = self.anonymizer.text(data)
            if any(control for _, control in self.open):
                self.anonymizer.report(data, written)
            self.out.append(html.escape(written, quote=False))

    # Comments are dropped: HTMLParser ignores them unless handle_comment is defined.
    def handle_decl(self, decl) -> None:
        self.out.append(f"<!{decl}>")


def anonymize(source: str, names: list[str] | None = None) -> str:
    return anonymize_page(source, names).html


def anonymize_page(
    source: str, names: list[str] | None = None, keep: Iterable[str] = ()
) -> Anonymized:
    """keep: replaced texts the user wants to keep as they are."""
    anonymizer = Anonymizer(names or [], keep)
    writer = _Writer(anonymizer)
    for parser in (_Collector(anonymizer), writer):
        parser.feed(source)
        parser.close()
    result = "".join(writer.out)
    if "<head>" in result:
        result = result.replace("<head>", '<head><meta charset="utf-8">', 1)
    else:
        result = f'<meta charset="utf-8">{result}'
    labels = anonymizer.labels
    replaced = {old: new for old, new in labels.items() if old != new}
    return Anonymized(
        html=result,
        kept=[old for old, new in labels.items() if old == new],
        replaced=replaced,
        locked={old for old in replaced if anonymizer.has_user_name(old)},
    )
