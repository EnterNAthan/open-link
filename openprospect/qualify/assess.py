"""Order of evaluation for one profile, in both modes. No database write."""

from collections.abc import Callable
from dataclasses import dataclass

from openprospect.core.contracts import Criterion, ProfileData, ScenarioSpec
from openprospect.core.models import Campaign, CompanyCheck
from openprospect.llm.api import LLMError, has_api_key
from openprospect.qualify import ai
from openprospect.qualify.rules import (
    PROFILE_EVALUATORS,
    UNKNOWN,
    Assessment,
    Outcome,
    decide,
    evaluate_company,
    evaluate_profile,
    required_failed,
)


@dataclass(frozen=True)
class CheckNeeded:
    criterion_id: str


def assess(
    spec: ScenarioSpec,
    profile: ProfileData,
    *,
    mode: str,
    threshold: int,
    company_url: str,
    find_check: Callable[[Criterion], CompanyCheck | None],
) -> Assessment | CheckNeeded:
    """Company criteria come last: they cost a visit, so a rejected profile never pays it."""
    outcomes = {
        c.id: evaluate_profile(c, profile) for c in spec.criteria if c.kind in PROFILE_EVALUATORS
    }
    use_ai = mode == Campaign.ValidationMode.AI
    if use_ai and not required_failed(spec, outcomes) and not has_api_key():
        # Fail before spending visits on a qualification that cannot finish.
        raise LLMError("Aucune clé API Anthropic : le mode IA est impossible.")

    for criterion in spec.criteria:
        if criterion.kind in PROFILE_EVALUATORS:
            continue
        if required_failed(spec, outcomes):
            break
        if not company_url:
            outcomes[criterion.id] = Outcome(UNKNOWN, f"{criterion.label} : entreprise inconnue.")
            continue
        check = find_check(criterion)
        if check is None:
            return CheckNeeded(criterion.id)
        outcomes[criterion.id] = evaluate_company(criterion, check)

    if use_ai and not required_failed(spec, outcomes):
        return ai.judge(spec, profile, outcomes, threshold)
    return decide(spec, outcomes, threshold)
