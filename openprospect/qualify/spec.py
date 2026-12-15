"""Validation of ScenarioVersion.spec (docs/DATA-MODEL.md)."""

from openprospect.core.contracts import Criterion, CriterionKind, ScenarioSpec
from openprospect.qualify.text import words


def _clean(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _clean_values(values: object) -> list[str]:
    if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
        raise ValueError("Les valeurs d'un critère doivent être une liste de textes.")
    unique: dict[tuple, str] = {}
    for value in map(_clean, values):
        if words(value):
            unique.setdefault(tuple(words(value)), value)
    return list(unique.values())


def _bound(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("L'effectif doit être un nombre entier positif.")
    return value


def clean_criterion(data: object) -> Criterion:
    if not isinstance(data, dict):
        raise ValueError("Critère illisible.")
    kind = data.get("kind")
    if kind not in set(CriterionKind):
        raise ValueError(f"Type de critère inconnu : {kind!r}.")
    label = _clean(data.get("label"))
    if not label:
        raise ValueError("Chaque critère doit avoir un libellé.")
    required = data.get("required", False)
    if not isinstance(required, bool):
        raise ValueError(f"« {label} » : « obligatoire » doit valoir vrai ou faux.")
    criterion = Criterion(id=_clean(data.get("id")), kind=kind, label=label, required=required)
    if not criterion.id:
        raise ValueError(f"« {label} » : identifiant manquant.")
    if kind == CriterionKind.COMPANY_SIZE:
        criterion.min, criterion.max = _bound(data.get("min")), _bound(data.get("max"))
        if criterion.min is None and criterion.max is None:
            raise ValueError(f"« {label} » : indiquez un effectif minimum ou maximum.")
        if None not in (criterion.min, criterion.max) and criterion.min > criterion.max:
            raise ValueError(f"« {label} » : le minimum dépasse le maximum.")
    else:
        criterion.values = _clean_values(data.get("values", []))
        if not criterion.values:
            raise ValueError(f"« {label} » : ajoutez au moins une valeur.")
    return criterion


def validate_spec(data: object) -> ScenarioSpec:
    """Return the cleaned spec. Raises ValueError with a message for the user."""
    if not isinstance(data, dict) or not isinstance(data.get("criteria"), list):
        raise ValueError("Le scénario doit contenir une liste de critères.")
    criteria = [clean_criterion(item) for item in data["criteria"]]
    ids = [criterion.id for criterion in criteria]
    if len(ids) != len(set(ids)):
        raise ValueError("Deux critères ont le même identifiant.")
    if not any(criterion.kind == CriterionKind.TITLE for criterion in criteria):
        raise ValueError("Ajoutez au moins un critère de poste : il sert à la recherche.")
    return ScenarioSpec(summary=_clean(data.get("summary")), criteria=criteria)
