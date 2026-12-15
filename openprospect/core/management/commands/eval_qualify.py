"""Manual evaluation on fictitious profiles. Never run in CI with --ai: it costs money."""

import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from openprospect.core.contracts import ProfileData, ScenarioSpec
from openprospect.core.models import CompanyCheck
from openprospect.llm.api import LLMError, has_api_key
from openprospect.qualify.api import default_searches, draft_spec, suggest_searches
from openprospect.qualify.assess import CheckNeeded, assess
from openprospect.qualify.spec import validate_spec

CASES_FILE = settings.BASE_DIR / "testdata" / "profiles" / "cases.json"


class Command(BaseCommand):
    help = "Évalue la qualification sur des profils fictifs."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--ai",
            action="store_true",
            help="Mode IA, puis critères et recherches proposés (appels payants).",
        )

    def handle(self, *args, ai: bool = False, **options) -> None:
        if ai and not has_api_key():
            raise CommandError("--ai demande une clé API Anthropic.")
        data = json.loads(CASES_FILE.read_text(encoding="utf-8"))
        try:
            failures = self._cases(data, "ai" if ai else "rules")
            if ai:
                for description in data["descriptions"]:
                    self._understand(description)
        except LLMError as error:
            raise CommandError(str(error)) from error
        if failures:
            raise CommandError(f"{failures} verdict(s) différent(s) de l'attendu.")

    def _cases(self, data: dict, mode: str) -> int:
        failures = 0
        for case in data["cases"]:
            scenario = data["scenarios"][case["scenario"]]
            checks = case.get("company", {})
            result = assess(
                validate_spec(scenario["spec"]),
                ProfileData.from_dict(case["profile"]),
                mode=mode,
                threshold=scenario["threshold"],
                company_url=case["profile"]["current_position"]["company_url"],
                find_check=lambda c, checks=checks: (
                    CompanyCheck(**checks[c.id]) if c.id in checks else None
                ),
            )
            expected = case.get("expected_ai", case["expected"]) if mode == "ai" else None
            expected = expected or case["expected"]
            if isinstance(result, CheckNeeded):
                got, reason = "check_company", result.criterion_id
            else:
                got, reason = result.verdict, result.reason
            failures += got != expected
            mark = "OK " if got == expected else "NON"
            self.stdout.write(f"{mark} {case['name']}: {got} (attendu {expected}). {reason}")
        total = len(data["cases"])
        self.stdout.write(f"Mode {mode} : {total - failures}/{total}")
        return failures

    def _understand(self, description: str) -> None:
        self.stdout.write(f"\n=== {description}")
        draft = draft_spec(description)
        self.stdout.write(json.dumps(draft.spec, ensure_ascii=False, indent=2))
        for question in draft.questions:
            self.stdout.write(f"Question : {question}")
        spec = ScenarioSpec.from_dict(draft.spec)
        self.stdout.write("Recherches sans IA :")
        for search in default_searches(spec):
            self.stdout.write(f"  {search.query}")
        self.stdout.write("Recherches proposées :")
        for search in suggest_searches(spec, []):
            self.stdout.write(f"  {search.query}  ({search.why})")
