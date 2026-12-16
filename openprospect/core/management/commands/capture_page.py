"""Capture LinkedIn pages that the user displays by hand, anonymized before writing."""

import re
from collections.abc import Iterator
from contextlib import contextmanager, suppress

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from playwright.sync_api import BrowserContext, CDPSession, Page, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from openprospect.core.anonymize import Anonymized, anonymize_page

TARGET_DIR = settings.BASE_DIR / "testdata" / "linkedin"
TODO_FILE = settings.BASE_DIR / ".claude" / "tasks" / "TODO.md"

# page.content() leaves shadow roots out. Closed ones cannot be detected.
_SHADOW_HOSTS_JS = """() => {
    const hosts = [];
    const walk = (root) => {
        for (const element of root.querySelectorAll('*')) {
            if (element.shadowRoot) {
                hosts.push(element.tagName.toLowerCase());
                walk(element.shadowRoot);
            }
        }
    };
    walk(document);
    return hosts;
}"""


# Styles are not saved, yet LinkedIn keeps hidden texts in the page ("1st" next to "2nd"):
# mark them. Done on an inert copy, the displayed page is never modified.
_SOURCE_JS = """() => {
    const copy = document.implementation.createHTMLDocument('');
    const root = copy.importNode(document.documentElement, true);
    const originals = document.documentElement.querySelectorAll('*');
    const copies = root.querySelectorAll('*');
    const hidden = new Set();
    originals.forEach((element, index) => {
        const style = getComputedStyle(element);
        if (style.display !== 'none' && style.visibility !== 'hidden') return;
        hidden.add(element);
        if (document.body.contains(element) && !hidden.has(element.parentElement)) {
            copies[index].setAttribute('data-capture-hidden', 'true');
        }
    });
    return '<!DOCTYPE html>' + root.outerHTML;
}"""


def guided_pages() -> list[tuple[str, str]]:
    """(name, instruction) rows of the capture table in TODO.md."""
    text = TODO_FILE.read_text(encoding="utf-8")
    section = text.partition("## Captures LinkedIn")[2].partition("\n## ")[0]
    return re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|\s*(.+?)\s*\|\s*$", section, re.MULTILINE)


class BrowserClosed(Exception):
    """The user closed the browser: there is nothing left to read."""


class Command(BaseCommand):
    help = "Enregistre des pages LinkedIn anonymisées dans testdata/linkedin/."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "name", nargs="?", help="ex. profile_connect. Sans nom : mode guidé."
        )

    def handle(self, *args, name: str | None = None, **options) -> None:
        if name is None:
            self._guided()
            return
        if not re.fullmatch(r"[a-z0-9_]+", name):
            raise CommandError("Nom invalide : minuscules, chiffres et « _ » uniquement.")
        with self._browser() as context:
            self.stdout.write(
                "Connectez-vous si besoin, puis affichez la page à la main."
            )
            sessions: dict[Page, CDPSession] = {}
            read = None
            while read is None:
                input("Appuyez sur Entrée quand la page est affichée. ")
                try:
                    read = self._read_active_tab(context, sessions)
                except BrowserClosed:
                    raise CommandError("Le navigateur est fermé : rien n'est enregistré.") from None
            source, shadow_hosts = read
            names = input(
                "Noms à remplacer (personnes et entreprises visibles, séparés par des "
                "virgules) : "
            )
        self._save(name, source, shadow_hosts, names.split(","), set())

    def _guided(self) -> None:
        pages = guided_pages()
        if not pages:
            raise CommandError(f"Aucune page à capturer trouvée dans {TODO_FILE}.")
        if all(self._target(name).exists() for name, _ in pages):
            self.stdout.write("Toutes les pages sont déjà enregistrées.")
            return
        # Kept in memory only, for this run: they hold personal data.
        names: list[str] = []
        keep: set[str] = set()
        sessions: dict[Page, CDPSession] = {}
        with self._browser() as context:
            self.stdout.write(
                "Connectez-vous si besoin. Pour chaque page, affichez-la à la main dans le "
                "navigateur puis revenez ici."
            )
            for number, (name, instruction) in enumerate(pages, 1):
                heading = f"\n[{number}/{len(pages)}] {name}"
                if self._target(name).exists():
                    self.stdout.write(f"{heading} : déjà enregistrée.")
                    continue
                self.stdout.write(f"{heading}\nPage à afficher : {instruction}")
                if not self._guided_capture(context, sessions, name, names, keep):
                    break
        missing = [name for name, _ in pages if not self._target(name).exists()]
        if missing:
            self.stdout.write(
                f"\nReste à enregistrer : {', '.join(missing)}. Relancez la commande."
            )
        else:
            self.stdout.write("\nToutes les pages sont enregistrées.")

    def _guided_capture(
        self,
        context: BrowserContext,
        sessions: dict[Page, CDPSession],
        name: str,
        names: list[str],
        keep: set[str],
    ) -> bool:
        """Handle one page. Returns False to stop the whole run."""
        while True:
            answer = input("Entrée : enregistrer, p : passer, q : quitter. ").strip().lower()
            if answer == "q":
                return False
            if answer == "p":
                return True
            if answer:
                continue
            try:
                read = self._read_active_tab(context, sessions)
            except BrowserClosed:
                self.stdout.write("Le navigateur est fermé : arrêt.")
                return False
            if read is not None:
                source, shadow_hosts = read
                break

        if names:
            self.stdout.write(f"Noms déjà mémorisés : {', '.join(names)}")
        typed = input(
            "Nouveaux noms à remplacer (personnes et entreprises visibles, séparés par des "
            "virgules), Entrée si aucun : "
        )
        names += [n for n in (part.strip() for part in typed.split(",")) if n and n not in names]
        self._save(name, source, shadow_hosts, names, keep)
        return True

    @contextmanager
    def _browser(self) -> Iterator[BrowserContext]:
        """Visible persistent Chromium. Opening LinkedIn is the only navigation ever made."""
        profile_dir = settings.DATA_DIR / "browser" / "default"
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(profile_dir), headless=False, no_viewport=True
            )
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto("https://www.linkedin.com/")
                yield context
            finally:
                context.close()

    def _read_active_tab(
        self, context: BrowserContext, sessions: dict[Page, CDPSession]
    ) -> tuple[str, list[str]] | None:
        """Read the tab in front. None: it cannot be read now (loading), ask again."""
        try:
            page = self._active_tab(context, sessions)
            if page is None:
                raise BrowserClosed
            self.stdout.write(f"Onglet lu : {page.title()} ({page.url})")
            return self._read(page)
        except PlaywrightError:
            if not context.pages:
                raise BrowserClosed from None
            self.stdout.write("Lecture impossible (page en cours de chargement ?).")
            return None

    def _active_tab(
        self, context: BrowserContext, sessions: dict[Page, CDPSession]
    ) -> Page | None:
        # A round trip lets Playwright learn about tabs opened while input() was blocking.
        for page in list(context.pages):
            with suppress(PlaywrightError):
                page.title()
        pages = [page for page in context.pages if not page.is_closed()]
        if len(pages) <= 1:
            return pages[0] if pages else None
        for page in pages:
            if page not in sessions:
                # Playwright makes every tab claim the focus: stop that to see the real one.
                sessions[page] = context.new_cdp_session(page)
                sessions[page].send("Emulation.setFocusEmulationEnabled", {"enabled": False})
        focused = [page for page in pages if page.evaluate("document.hasFocus()")]
        if len(focused) == 1:
            return focused[0]
        self.stdout.write("Plusieurs onglets ouverts, l'onglet actif n'est pas identifiable :")
        for number, page in enumerate(pages, 1):
            self.stdout.write(f"  {number}. {page.title()} ({page.url})")
        while True:
            answer = input("Numéro de l'onglet à lire : ").strip()
            if answer.isdecimal() and 0 < int(answer) <= len(pages):
                return pages[int(answer) - 1]

    def _read(self, page: Page) -> tuple[str, list[str]]:
        return page.evaluate(_SOURCE_JS), page.evaluate(_SHADOW_HOSTS_JS)

    def _target(self, name: str):
        return TARGET_DIR / f"{name}.html"

    def _save(
        self,
        name: str,
        source: str,
        shadow_hosts: list[str],
        names: list[str],
        keep: set[str],
    ) -> None:
        """Anonymize, ask about replaced labels (added to keep), then write."""
        if shadow_hosts:
            self.stdout.write(
                self.style.WARNING(
                    f"Attention : la page contient du shadow DOM ({len(shadow_hosts)} "
                    f"élément(s) : {', '.join(sorted(set(shadow_hosts)))}). Son contenu "
                    "n'est PAS enregistré."
                )
            )
        result = anonymize_page(source, names, keep)
        if chosen := self._ask_labels_to_keep(result):
            keep.update(chosen)
            result = anonymize_page(source, names, keep)

        TARGET_DIR.mkdir(parents=True, exist_ok=True)
        target = self._target(name)
        target.write_text(result.html, encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"Enregistré : {target}"))
        self.stdout.write(
            self.style.WARNING(
                "À relire avant de commiter : vérifiez qu'aucun nom, identifiant ou texte "
                "personnel ne reste."
            )
        )

    def _ask_labels_to_keep(self, result: Anonymized) -> list[str]:
        """Terminal only: these texts may hold personal data and are never written."""
        self.stdout.write("\nLibellés de boutons, menus et aria-label conservés :")
        for label in result.kept:
            self.stdout.write(f"  - {label}")
        self.stdout.write("\nLibellés remplacés :")
        choices = [label for label in result.replaced if label not in result.locked]
        for number, label in enumerate(choices, 1):
            self.stdout.write(f"  {number}. {label}  ->  {result.replaced[label]}")
        for label in result.locked:
            self.stdout.write(f"  (nom saisi, non conservable) {label}")
        if not choices:
            return []
        while True:
            answer = input(
                "Numéros des libellés d'interface à conserver (ex. 1,3), jamais un nom de "
                "personne ou d'entreprise. Entrée pour aucun : "
            )
            numbers = [part for part in re.split(r"[,; ]+", answer) if part]
            if all(n.isdecimal() and 0 < int(n) <= len(choices) for n in numbers):
                return [choices[int(n) - 1] for n in numbers]
            self.stdout.write("Choix non reconnu.")
