"""Unrecognised locations, and requalification after an AI failure."""

import pytest

from openprospect.core import models, services
from openprospect.core.contracts import (
    Criterion,
    Position,
    ProfileData,
    ScenarioSpec,
    SearchCard,
)
from openprospect.llm import api as llm
from openprospect.qualify import ai, api, handlers

SPEC = ScenarioSpec(criteria=[Criterion("c1", "location", "En France", ["France"], True)])
ELSEWHERE = ["Ville de Paris et périphérie", "Greater Lyon Area"]


@pytest.mark.parametrize("location", ELSEWHERE)
def test_unrecognised_location_is_unknown_not_rejected(location):
    assert api.prescreen(SearchCard("X", "Poste", location, "u"), SPEC) is True
    assert api.precheck(ProfileData(location=location), SPEC).result == "unknown"


@pytest.fixture
def campaign(make_campaign, monkeypatch, settings):
    settings.ANTHROPIC_API_KEY = "sk-ant-test"

    def down(*args):
        raise llm.LLMError("API injoignable")

    monkeypatch.setattr(ai, "complete_json", down)
    return make_campaign(flow="qualify_first", validation_mode="ai")


@pytest.fixture
def lead_in(campaign, make_lead):
    def make(status="extracted", **fields):
        data = ProfileData(current_position=Position(title="Developer")).to_dict()
        return make_lead(campaign=campaign, status=status, profile=data, **fields)

    return make


def fail(lead):
    job = models.Job(account=lead.campaign.account, lead=lead, kind="qualify")
    assert handlers.qualify(job, None) == []


def queued():
    jobs = models.Job.objects.filter(kind="qualify", status="pending")
    return set(jobs.values_list("lead", flat=True))


def test_requalify_pending_recreates_failed_jobs_once(campaign, lead_in, make_lead):
    logged, crashed = lead_in(), lead_in(status="accepted")
    fail(logged)
    models.Job.objects.create(
        account=campaign.account, lead=crashed, kind="qualify", status="failed"
    )
    lead_in()  # never attempted
    other = make_lead(profile=logged.profile)  # another campaign
    models.Job.objects.create(
        account=other.campaign.account, lead=other, kind="qualify", status="failed"
    )

    assert api.requalify_pending(campaign) == 2
    assert queued() == {logged.pk, crashed.pk}
    assert api.requalify_pending(campaign) == 0


def test_requalify_pending_leaves_decisions_and_running_checks(campaign, lead_in):
    judged, refused, waiting = lead_in(), lead_in(), lead_in()
    for lead in (judged, refused, waiting):
        fail(lead)
    services.set_verdict(judged, "rejected", "Vu à la main.")
    services.reject_lead(refused, "Non.")
    services.enqueue(
        campaign.account, "check_company", lead=waiting, payload={"criterion_id": "c2"}
    )

    assert api.requalify_pending(campaign) == 0
    assert queued() == set()
