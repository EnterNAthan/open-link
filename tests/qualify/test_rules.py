"""Spec validation, text matching, criteria and rules verdict. No database needed."""

import pytest

from openprospect.core.contracts import (
    Criterion,
    Experience,
    Position,
    ProfileData,
    ScenarioSpec,
    SearchCard,
)
from openprospect.core.models import CompanyCheck
from openprospect.llm import api as llm
from openprospect.qualify import api, rules
from openprospect.qualify.spec import validate_spec
from openprospect.qualify.text import contains


def criterion(kind, values=None, required=True, cid="c1", **extra):
    return Criterion(cid, kind, kind, values or [], required, **extra)


def profile(title="Tech Lead", location="Nantes, France", **fields):
    return ProfileData(
        headline=title, location=location, current_position=Position(title=title), **fields
    )


@pytest.mark.parametrize(
    "text, value, expected",
    [
        ("Ingénieur SRE", "sre", True),
        ("presre", "SRE", False),
        ("Développeuse senior", "developpeuse", True),
        ("Tech-Lead", "Tech Lead", True),
        ("Lead of Tech", "Tech Lead", False),
        ("Développeur C++", "C", False),
        ("Développeur C++", "C++", True),
        ("Expert .NET", ".net", True),
        ("Anything", "!!!", False),
    ],
)
def test_contains(text, value, expected):
    assert contains(text, value) is expected


def test_validate_spec_cleans_values():
    raw = {
        "criteria": [
            {
                "id": " c1 ",
                "kind": "title",
                "label": "  Poste ",
                "values": [" Tech  Lead", "tech lead", "", "--"],
            }
        ]
    }
    cleaned = validate_spec(raw).criteria[0]
    assert (cleaned.id, cleaned.label, cleaned.values) == ("c1", "Poste", ["Tech Lead"])


TITLE = {"id": "c1", "kind": "title", "label": "Poste", "values": ["CTO"]}
SIZE = {"id": "c2", "kind": "company_size", "label": "Taille", "min": 10, "max": 50}


@pytest.mark.parametrize(
    "criteria",
    [
        [],
        [SIZE],
        [TITLE, TITLE],
        [TITLE | {"kind": "unknown"}],
        [TITLE | {"values": []}],
        [TITLE | {"values": "CTO"}],
        [TITLE | {"id": ""}],
        [TITLE | {"label": ""}],
        [TITLE | {"required": "yes"}],
        [TITLE, SIZE | {"min": 60}],
        [TITLE, SIZE | {"min": None, "max": None}],
        [TITLE, SIZE | {"min": -1}],
        [TITLE, SIZE | {"max": "50"}],
    ],
)
def test_validate_spec_refuses(criteria):
    with pytest.raises(ValueError):
        validate_spec({"criteria": criteria})


@pytest.mark.parametrize(
    "kind, values, data, expected",
    [
        ("title", ["Tech Lead"], profile(), "met"),
        ("title", ["CTO"], profile(), "not_met"),
        ("title", ["CTO"], profile(title=""), "unknown"),
        ("location", ["France"], profile(), "met"),
        ("location", ["Lyon"], profile(), "unknown"),
        ("location", ["Lyon"], profile(location=""), "unknown"),
        ("profile_contains", ["lead"], profile(), "met"),
        ("profile_contains", ["rust"], profile(), "not_met"),
        ("profile_contains", ["rust"], ProfileData(), "unknown"),
        ("profile_excludes", ["freelance"], profile(), "met"),
        ("profile_excludes", ["lead"], profile(), "not_met"),
        ("profile_excludes", ["lead"], ProfileData(), "unknown"),
        ("free", ["Question ?"], profile(), "unknown"),
    ],
)
def test_profile_criteria(kind, values, data, expected):
    assert rules.evaluate_profile(criterion(kind, values), data).result == expected


def check(result="unknown", member_count=None):
    return CompanyCheck(result=result, member_count=member_count)


@pytest.mark.parametrize(
    "kind, data, expected",
    [
        ("company_has_title", check("found"), "met"),
        ("company_has_title", check("not_found"), "not_met"),
        ("company_has_title", check(), "unknown"),
        ("company_lacks_title", check("not_found"), "met"),
        ("company_lacks_title", check("found"), "not_met"),
        ("company_lacks_title", check(), "unknown"),
        ("company_size", check(member_count=30), "met"),
        ("company_size", check(member_count=51), "not_met"),
        ("company_size", check(), "unknown"),
    ],
)
def test_company_criteria(kind, data, expected):
    item = criterion(kind, ["DevOps"], min=10, max=50)
    assert rules.evaluate_company(item, data).result == expected


def test_absence_is_worded_as_a_search_result():
    item = criterion("company_lacks_title", ["DevOps"])
    assert "aucun DevOps trouvé sur LinkedIn" in rules.evaluate_company(
        item, check("not_found")
    ).reason


@pytest.mark.parametrize(
    "required, result, verdict",
    [
        (True, "met", "qualified"),
        (True, "not_met", "rejected"),
        (True, "unknown", "unsure"),
        (False, "met", "qualified"),
        (False, "not_met", "unsure"),
        (False, "unknown", "unsure"),
    ],
)
@pytest.mark.parametrize(
    "kind",
    [
        "title",
        "location",
        "profile_contains",
        "profile_excludes",
        "company_has_title",
        "company_lacks_title",
        "company_size",
        "free",
    ],
)
def test_verdict_for_each_kind_required_or_not(kind, required, result, verdict):
    spec = ScenarioSpec(criteria=[criterion(kind, required=required)])
    outcomes = {"c1": rules.Outcome(result, "Fait.")}
    assert rules.decide(spec, outcomes, threshold=70).verdict == verdict


def test_score_under_threshold_is_unsure():
    spec = ScenarioSpec(
        criteria=[criterion("title"), criterion("location", required=False, cid="c2")]
    )
    outcomes = {"c1": rules.Outcome("met"), "c2": rules.Outcome("not_met")}
    assert rules.decide(spec, outcomes, 70).score == 50
    assert rules.decide(spec, outcomes, 70).verdict == "unsure"
    assert rules.decide(spec, outcomes, 50).verdict == "qualified"


SPEC = ScenarioSpec(
    criteria=[
        criterion("title", ["Lead Dev"]),
        criterion("location", ["France"], cid="c2"),
        criterion("profile_excludes", ["freelance"], cid="c3"),
        criterion("company_lacks_title", ["DevOps"], cid="c4"),
        criterion("free", ["SaaS ?"], cid="c5"),
    ]
)


@pytest.mark.parametrize(
    "headline, location, kept",
    [
        ("CEO", "Paris, France", True),  # the card title alone never refuses
        ("CEO", "", True),
        ("Lead Dev", "Bruxelles, Belgique", True),
        ("Lead Dev freelance", "Paris, France", False),
    ],
)
def test_prescreen(headline, location, kept):
    card = SearchCard("Freelance Name", headline, location, "https://www.linkedin.com/in/x/")
    assert api.prescreen(card, SPEC) is kept


def test_precheck_ignores_company_free_and_never_calls_the_model(monkeypatch):
    monkeypatch.setattr(llm, "complete_json", lambda *args: pytest.fail("model called"))
    assert api.precheck(profile(title="Lead Dev"), SPEC).result == "met"


def test_former_title_does_not_count():
    data = profile(title="CEO", experiences=[Experience(title="Lead Dev")])
    assert api.precheck(data, SPEC).result == "not_met"


def test_precheck_not_met_wins_over_unknown():
    excluded = profile(title="", about="freelance")
    assert api.precheck(excluded, SPEC).result == "not_met"
    assert api.precheck(profile(title="", location="France"), SPEC).result == "unknown"


def test_titles_key_ignores_order_case_and_accents():
    first = criterion("company_has_title", ["SRE", "Ingénieur DevOps"])
    second = criterion("company_lacks_title", ["ingenieur devops", "sre"])
    assert api.titles_key(first) == api.titles_key(second) == "ingenieur devops|sre"
    assert api.titles_key(criterion("company_size", min=1)) == ""


def test_default_searches_quote_each_title():
    spec = ScenarioSpec(criteria=[criterion("title", ["CTO", "Directeur technique"])])
    assert [s.query for s in api.default_searches(spec)] == ['"CTO"', '"Directeur technique"']
