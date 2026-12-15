"""Public functions of the qualification brick (docs/CONTRACTS.md)."""

from django.db import transaction
from django.db.models import Count, Max, Q

from openprospect.core import services
from openprospect.core.contracts import (
    Criterion,
    CriterionKind,
    Draft,
    Precheck,
    ProfileData,
    ScenarioSpec,
    SearchCard,
    SearchQuery,
    SearchYield,
)
from openprospect.core.models import (
    Campaign,
    Invitation,
    Job,
    Lead,
    Qualification,
    Scenario,
    ScenarioVersion,
)
from openprospect.qualify import ai
from openprospect.qualify.rules import MET, NOT_MET, UNKNOWN, evaluate_profile
from openprospect.qualify.spec import validate_spec
from openprospect.qualify.text import words

# Start of the activity log message the handler writes; requalify_pending looks for it.
AI_FAILURE = "Qualification par IA impossible."

_CARD_KINDS = (CriterionKind.LOCATION, CriterionKind.PROFILE_EXCLUDES)
_PRECHECK_KINDS = (CriterionKind.TITLE, CriterionKind.PROFILE_CONTAINS, *_CARD_KINDS)
_SENT = (Invitation.Status.SENT, Invitation.Status.UNCONFIRMED, Invitation.Status.ACCEPTED)


def titles_key(criterion: Criterion) -> str:
    """CompanyCheck.titles_key: the only format, for the writer and the reader."""
    if criterion.kind == CriterionKind.COMPANY_SIZE:
        return ""
    return "|".join(sorted({" ".join(words(value)) for value in criterion.values}))[:500]


def prescreen(card: SearchCard, spec: ScenarioSpec) -> bool:
    """False only when certain. The card headline is not always the current job."""
    profile = ProfileData(headline=card.headline, location=card.location)
    return not any(
        criterion.required
        and criterion.kind in _CARD_KINDS
        and evaluate_profile(criterion, profile).result == NOT_MET
        for criterion in spec.criteria
    )


def precheck(profile: ProfileData, spec: ScenarioSpec) -> Precheck:
    """Required free criteria only: no company, no free question, no AI."""
    outcomes = [
        evaluate_profile(criterion, profile)
        for criterion in spec.criteria
        if criterion.required and criterion.kind in _PRECHECK_KINDS
    ]
    for result in (NOT_MET, UNKNOWN):
        if reasons := [o.reason for o in outcomes if o.result == result]:
            return Precheck(result, " ".join(reasons))
    return Precheck(MET)


@transaction.atomic
def create_version(scenario: Scenario, spec: dict, threshold: int) -> ScenarioVersion:
    """Validate, clean and save a new version. Raises ValueError."""
    cleaned = validate_spec(spec)
    if type(threshold) is not int or not 0 <= threshold <= 100:
        raise ValueError("Le seuil doit être un nombre entre 0 et 100.")
    last = scenario.versions.aggregate(last=Max("number"))["last"] or 0
    return ScenarioVersion.objects.create(
        scenario=scenario, number=last + 1, spec=cleaned.to_dict(), threshold=threshold
    )


@transaction.atomic
def requalify_pending(campaign: Campaign) -> int:
    """Queue again the qualifications that failed. Returns the number of jobs created."""
    busy = Job.objects.filter(
        lead__campaign=campaign,
        kind__in=("qualify", "check_company"),
        status__in=(Job.Status.PENDING, Job.Status.RUNNING),
    )
    leads = (
        campaign.leads.filter(verdict=Lead.Verdict.NONE)
        .filter(
            Q(jobs__kind="qualify", jobs__status=Job.Status.FAILED)
            | Q(activity__message__startswith=AI_FAILURE)
        )
        .exclude(status=Lead.Status.SKIPPED)
        .exclude(qualifications__mode=Qualification.Mode.HUMAN)
        .exclude(pk__in=busy.values("lead"))
        .distinct()
    )
    for lead in leads:
        services.enqueue(campaign.account, "qualify", lead=lead)
    return len(leads)


def draft_spec(description: str) -> Draft:
    """Needs an API key. Raises LLMError."""
    if not description.strip():
        raise ValueError("Décrivez d'abord la personne que vous cherchez.")
    return ai.draft_spec(description.strip())


def default_searches(spec: ScenarioSpec) -> list[SearchQuery]:
    """One search per title value, without AI."""
    return [
        SearchQuery(label=value, query=f'"{value}"')
        for criterion in spec.criteria
        if criterion.kind == CriterionKind.TITLE
        for value in criterion.values
    ]


def suggest_searches(spec: ScenarioSpec, past: list[SearchYield]) -> list[SearchQuery]:
    """Needs an API key. Raises LLMError."""
    return ai.suggest_searches(spec, past)


def search_yields(campaign: Campaign) -> list[SearchYield]:
    sources = campaign.sources.annotate(
        collected=Count("leads"),
        invited=Count("leads", filter=Q(leads__invitation__status__in=_SENT)),
        accepted=Count(
            "leads", filter=Q(leads__invitation__status=Invitation.Status.ACCEPTED)
        ),
        qualified=Count("leads", filter=Q(leads__verdict=Lead.Verdict.QUALIFIED)),
    ).order_by("position", "id")
    return [
        SearchYield(
            query=source.query or source.search_url,
            collected=source.collected,
            invited=source.invited,
            accepted=source.accepted,
            qualified=source.qualified,
        )
        for source in sources
    ]
