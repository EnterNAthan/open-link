"""Pure evaluation: one function per criterion kind, then the rules verdict."""

from dataclasses import dataclass, field

from openprospect.core.contracts import Criterion, CriterionKind, ProfileData, ScenarioSpec
from openprospect.core.models import CompanyCheck
from openprospect.qualify.text import contains

MET, NOT_MET, UNKNOWN = "met", "not_met", "unknown"
QUALIFIED, UNSURE, REJECTED = "qualified", "unsure", "rejected"


@dataclass(frozen=True)
class Outcome:
    result: str  # met | not_met | unknown
    reason: str = ""


@dataclass(frozen=True)
class Assessment:
    verdict: str
    score: int
    reason: str
    signals: list[str] = field(default_factory=list)
    model: str = ""


def _profile_text(profile: ProfileData) -> list[str]:
    """Everything a word criterion looks at. Kept in parts so that no match spans two fields."""
    parts = [
        profile.headline,
        profile.about,
        profile.location,
        profile.current_position.title,
        profile.current_position.company,
    ]
    for experience in profile.experiences:
        parts += [experience.title, experience.company]
    return [part for part in parts if part]


def _found(criterion: Criterion, texts: list[str]) -> list[str]:
    return [value for value in criterion.values if any(contains(text, value) for text in texts)]


def _title(criterion: Criterion, profile: ProfileData) -> Outcome:
    title = profile.current_position.title
    if not title:
        return Outcome(UNKNOWN, f"{criterion.label} : poste actuel inconnu.")
    if _found(criterion, [title]):
        return Outcome(MET, f"{criterion.label} : poste actuel « {title} ».")
    return Outcome(NOT_MET, f"{criterion.label} : non, poste actuel « {title} ».")


def _location(criterion: Criterion, profile: ProfileData) -> Outcome:
    if not profile.location:
        return Outcome(UNKNOWN, f"{criterion.label} : lieu non renseigné.")
    if _found(criterion, [profile.location]):
        return Outcome(MET, f"{criterion.label} : lieu « {profile.location} ».")
    # Never NOT_MET: "Greater Lyon Area" is in France, and text alone cannot tell.
    return Outcome(UNKNOWN, f"{criterion.label} : lieu « {profile.location} » non reconnu.")


def _contains(criterion: Criterion, profile: ProfileData) -> Outcome:
    texts = _profile_text(profile)
    if not texts:
        return Outcome(UNKNOWN, f"{criterion.label} : profil vide.")
    if found := _found(criterion, texts):
        return Outcome(MET, f"{criterion.label} : « {', '.join(found)} » dans le profil.")
    return Outcome(NOT_MET, f"{criterion.label} : aucun des termes dans le profil.")


def _excludes(criterion: Criterion, profile: ProfileData) -> Outcome:
    texts = _profile_text(profile)
    if not texts:
        return Outcome(UNKNOWN, f"{criterion.label} : profil vide.")
    if found := _found(criterion, texts):
        return Outcome(NOT_MET, f"{criterion.label} : « {', '.join(found)} » dans le profil.")
    return Outcome(MET, f"{criterion.label} : aucun terme exclu dans le profil.")


def _free(criterion: Criterion, profile: ProfileData) -> Outcome:
    return Outcome(UNKNOWN, f"{criterion.label} : question libre, jugée seulement en mode IA.")


# Criteria that only need the profile. Company criteria need a CompanyCheck.
PROFILE_EVALUATORS = {
    CriterionKind.TITLE: _title,
    CriterionKind.LOCATION: _location,
    CriterionKind.PROFILE_CONTAINS: _contains,
    CriterionKind.PROFILE_EXCLUDES: _excludes,
    CriterionKind.FREE: _free,
}


def evaluate_profile(criterion: Criterion, profile: ProfileData) -> Outcome:
    return PROFILE_EVALUATORS[criterion.kind](criterion, profile)


def _company_size(criterion: Criterion, check: CompanyCheck) -> Outcome:
    count = check.member_count
    if count is None:
        return Outcome(UNKNOWN, f"{criterion.label} : effectif inconnu sur LinkedIn.")
    too_small = criterion.min is not None and count < criterion.min
    too_big = criterion.max is not None and count > criterion.max
    result = NOT_MET if too_small or too_big else MET
    return Outcome(result, f"{criterion.label} : {count} membres visibles sur LinkedIn.")


def evaluate_company(criterion: Criterion, check: CompanyCheck) -> Outcome:
    if criterion.kind == CriterionKind.COMPANY_SIZE:
        return _company_size(criterion, check)
    titles = ", ".join(criterion.values)
    if check.result == CompanyCheck.Result.UNKNOWN:
        return Outcome(UNKNOWN, f"{criterion.label} : vérification impossible sur LinkedIn.")
    found = check.result == CompanyCheck.Result.FOUND
    wanted = criterion.kind == CriterionKind.COMPANY_HAS_TITLE
    fact = f"{titles} trouvé sur LinkedIn" if found else f"aucun {titles} trouvé sur LinkedIn"
    return Outcome(MET if found == wanted else NOT_MET, f"{criterion.label} : {fact}.")


def required_failed(spec: ScenarioSpec, outcomes: dict[str, Outcome]) -> bool:
    return any(
        c.required and c.id in outcomes and outcomes[c.id].result == NOT_MET for c in spec.criteria
    )


def decide(spec: ScenarioSpec, outcomes: dict[str, Outcome], threshold: int) -> Assessment:
    """Rules verdict. A criterion without outcome was not evaluated: it counts as not met."""
    pairs = [(c, outcomes.get(c.id, Outcome(UNKNOWN))) for c in spec.criteria]
    met = [o.reason for _, o in pairs if o.result == MET]
    score = round(100 * len(met) / len(pairs))

    def reasons(result: str, required_only: bool = True) -> str:
        return " ".join(
            o.reason
            for c, o in pairs
            if o.result == result and o.reason and (c.required or not required_only)
        )

    if failed := reasons(NOT_MET):
        return Assessment(REJECTED, score, failed)
    if unknown := reasons(UNKNOWN):
        return Assessment(UNSURE, score, unknown)
    if score < threshold:
        missed = " ".join(o.reason for _, o in pairs if o.result != MET and o.reason)
        return Assessment(UNSURE, score, f"Score {score} sous le seuil de {threshold}. {missed}")
    return Assessment(QUALIFIED, score, " ".join(met))
