"""Capture a LinkedIn page that the user displays by hand, anonymized before writing."""

import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from playwright.sync_api import sync_playwright

from openprospect.core.anonymize import Anonymized, anonymize_page

TARGET_DIR = settings.BASE_DIR / "testdata" / "linkedin"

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


class Command(BaseCommand):
    help = "Enregistre une page LinkedIn anonymisée dans testdata/linkedin/."

    def add_arguments(self, parser) -> None:
        parser.add_argument("name", help="ex. profile_connect")

    def handle(self, *args, name: str, **options) -> None:
        if not re.fullmatch(r"[a-z0-9_]+", name):
            raise CommandError("Nom invalide : minuscules, chiffres et « _ » uniquement.")
        profile_dir = settings.DATA_DIR / "browser" / "default"
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(profile_dir), headless=False, no_viewport=True
            )
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto("https://www.linkedin.com/")
                self.stdout.write(
                    "Connectez-vous si besoin, puis affichez la page à la main "
                    "(un seul onglet ouvert)."
                )
                input("Appuyez sur Entrée quand la page est affichée. ")
                names = input(
                    "Noms à remplacer (personnes et entreprises visibles, séparés par des "
                    "virgules) : "
                )
                source = context.pages[-1].content()
                shadow_hosts = context.pages[-1].evaluate(_SHADOW_HOSTS_JS)
            finally:
                context.close()

        if shadow_hosts:
            self.stdout.write(
                self.style.WARNING(
                    f"Attention : la page contient du shadow DOM ({len(shadow_hosts)} "
                    f"élément(s) : {', '.join(sorted(set(shadow_hosts)))}). Son contenu "
                    "n'est PAS enregistré."
                )
            )
        names = names.split(",")
        result = anonymize_page(source, names)
        if keep := self._ask_labels_to_keep(result):
            result = anonymize_page(source, names, keep)

        TARGET_DIR.mkdir(parents=True, exist_ok=True)
        target = TARGET_DIR / f"{name}.html"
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
