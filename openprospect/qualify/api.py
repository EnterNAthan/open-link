"""Brick 04."""

from django.db import transaction
from django.db.models import Max

from openprospect.core.contracts import (
    CriterionKind,
    Draft,
    Precheck,
    ProfileData,
    ScenarioSpec,
    SearchCard,
    SearchQuery,
    SearchYield,
)
from openprospect.core.models import Campaign, Scenario, ScenarioVersion


def prescreen(card: SearchCard, spec: ScenarioSpec) -> bool:
    raise NotImplementedError("brick 04")


def precheck(profile: ProfileData, spec: ScenarioSpec) -> Precheck:
    """Required free criteria only: no company, no free question, no AI."""
    raise NotImplementedError("brick 04")


@transaction.atomic
def create_version(scenario: Scenario, spec: dict, threshold: int) -> ScenarioVersion:
    """Saves without validating until brick 04."""
    last = scenario.versions.aggregate(last=Max("number"))["last"] or 0
    return ScenarioVersion.objects.create(
        scenario=scenario, number=last + 1, spec=spec, threshold=threshold
    )


def draft_spec(description: str) -> Draft:
    raise NotImplementedError("brick 04")


def default_searches(spec: ScenarioSpec) -> list[SearchQuery]:
    """One search per title value, without AI."""
    return [
        SearchQuery(label=value, query=f'"{value}"')
        for criterion in spec.criteria
        if criterion.kind == CriterionKind.TITLE
        for value in criterion.values
    ]


def suggest_searches(spec: ScenarioSpec, past: list[SearchYield]) -> list[SearchQuery]:
    raise NotImplementedError("brick 04")


def search_yields(campaign: Campaign) -> list[SearchYield]:
    raise NotImplementedError("brick 04")
