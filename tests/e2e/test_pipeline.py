"""The whole pipeline offline: no brick function is faked.

Real worker, real limits and schedule, real guard, real handlers, real qualification. Only
Chromium is offline: LinkedIn's pages are served from memory (tests/e2e/pages.py).
"""

import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from openprospect.core import services
from openprospect.core.models import Campaign, CompanyCheck, Invitation, Job, Lead, Source
from openprospect.linkedin import guard
from openprospect.linkedin import selectors as sel
from openprospect.search.api import page_url
from openprospect.worker.loop import Worker
from tests.e2e.pages import LINKEDIN, company_tab, connections, filtered_url, profile
from tests.search.conftest import EMPTY_PAGE, SEARCH_URL, result_page

START = datetime(2027, 1, 4, 9, 30, tzinfo=ZoneInfo("Europe/Paris"))  # a Monday
QUALIFIED, REJECTED = Lead.Verdict.QUALIFIED, Lead.Verdict.REJECTED

TITLE = {"id": "c1", "kind": "title", "label": "Poste", "values": ["Developer"], "required": True}
# Two different scenarios: one with a company criterion, one without.
WITH_COMPANY = {
    "summary": "",
    "criteria": [
        TITLE,
        {
            "id": "c2",
            "kind": "company_lacks_title",
            "label": "Pas de DevOps",
            "values": ["DevOps"],
            "required": True,
        },
    ],
}
WITHOUT_COMPANY = {
    "summary": "",
    "criteria": [
        TITLE,
        {"id": "c2", "kind": "location", "label": "Lyon", "values": ["Lyon"], "required": True},
    ],
}

# (public_id, name, card headline, headline on the profile page, company, company number)
# Dan's card is out of date: the control on his profile page refuses him.
PEOPLE = [
    ("ana", "Ana Martin", "Developer", "Developer", "acme", 1001),  # her company has a DevOps
    ("ben", "Ben Durand", "Developer", "Developer", "bolt", 1002),
    ("dan", "Dan Roux", "Developer", "Chef de projet", "dune", 1004),  # profile: not a developer
]


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def world(fake_browser, make_account, settings):
    settings.DRY_RUN = False  # the clicks go to the offline pages only
    account = make_account(warmup=False, connected_at=START)
    fake_browser.guard = lambda page: guard.check(page, account)
    fake_browser.close = lambda: None  # the worker closes an idle browser: the next job reopens it
    clock = Clock()
    worker = Worker(lambda _account: fake_browser, clock=clock, rng=random.Random(1))

    pages = fake_browser.pages
    pages[page_url(SEARCH_URL, 1)] = result_page([(p[0], p[1], p[2], "Lyon") for p in PEOPLE])
    pages[page_url(SEARCH_URL, 2)] = EMPTY_PAGE
    for public_id, name, _card, headline, company, number in PEOPLE:
        pages[f"{LINKEDIN}/in/{public_id}/"] = profile(public_id, name, headline, company)
        pages[f"{LINKEDIN}/company/{company}/people/"] = company_tab(number)
        # Only Ana's company employs a DevOps.
        devops = result_page([("x", "Eve", "DevOps Engineer at Acme", "Lyon")])
        pages[filtered_url(number) + "%22DevOps%22"] = devops if number == 1001 else EMPTY_PAGE
    pages[sel.CONNECTIONS_URL] = connections([])

    class World:
        pass

    w = World()
    w.account, w.clock, w.worker, w.pages = account, clock, worker, pages
    return w


def drain(world) -> None:
    """Let the worker run until nothing is left to do, like a day of work."""
    for _ in range(500):
        if world.worker.tick():
            world.clock.now += timedelta(minutes=2)
        elif Job.objects.filter(status__in=(Job.Status.PENDING, Job.Status.RUNNING)).exists():
            world.clock.now += timedelta(minutes=15)
        else:
            return
    left = list(Job.objects.filter(status=Job.Status.PENDING))
    raise AssertionError(f"Le pipeline ne se termine pas : {left}")


def launch(world, make_campaign, spec, flow) -> Campaign:
    campaign = make_campaign(account=world.account, spec=spec, flow=flow)
    Source.objects.create(campaign=campaign, label="Developers", search_url=SEARCH_URL)
    services.start_campaign(campaign)
    drain(world)
    return campaign


def lead(campaign: Campaign, public_id: str) -> Lead:
    return Lead.objects.get(campaign=campaign, public_id=public_id)


def next_day(world) -> None:
    world.clock.now = (world.clock.now + timedelta(days=1)).replace(hour=10, minute=0)
    while world.clock.now.weekday() > 4:
        world.clock.now += timedelta(days=1)


def accept(world, *public_ids: str) -> None:
    world.pages[sel.CONNECTIONS_URL] = connections(list(public_ids))
    next_day(world)
    drain(world)


@pytest.mark.parametrize(
    ("spec", "verdicts"),
    [
        (WITH_COMPANY, {"ana": REJECTED, "ben": QUALIFIED}),
        (WITHOUT_COMPANY, {"ana": QUALIFIED, "ben": QUALIFIED}),
    ],
    ids=["with_company", "without_company"],
)
def test_invite_first(world, make_campaign, spec, verdicts):
    campaign = launch(world, make_campaign, spec, Campaign.Flow.INVITE_FIRST)

    # Search: the source is read to its end.
    source = campaign.sources.get()
    assert (source.status, source.collected_count) == (Source.Status.DONE, 3)
    collected = campaign.leads.filter(status=Lead.Status.COLLECTED)
    assert {item.public_id for item in collected} == {"ana", "ben", "dan"}

    # Batch approval, then the control on the page: Dan is not a developer on his profile.
    services.approve_leads(collected)
    drain(world)
    dan = lead(campaign, "dan")
    assert (dan.status, dan.invitation.status) == (Lead.Status.SKIPPED, Invitation.Status.FAILED)
    for public_id in ("ana", "ben"):
        found = lead(campaign, public_id)
        assert (found.status, found.invitation.status) == ("invited", "sent")
        assert found.profile["full_name"]

    # The next day, two people accepted: they are qualified, the company is checked if asked.
    accept(world, "ana", "ben")
    for public_id, verdict in verdicts.items():
        found = lead(campaign, public_id)
        assert found.status == Lead.Status.ACCEPTED
        assert found.verdict == verdict, found.qualifications.last().reason
    checks = CompanyCheck.objects.count()
    assert checks == (2 if spec is WITH_COMPANY else 0)
    assert not Job.objects.filter(status__in=("pending", "running", "failed")).exists()


@pytest.mark.parametrize(
    ("spec", "verdicts"),
    [
        (WITH_COMPANY, {"ana": REJECTED, "ben": QUALIFIED, "dan": REJECTED}),
        (WITHOUT_COMPANY, {"ana": QUALIFIED, "ben": QUALIFIED, "dan": REJECTED}),
    ],
    ids=["with_company", "without_company"],
)
def test_qualify_first(world, make_campaign, spec, verdicts):
    campaign = launch(world, make_campaign, spec, Campaign.Flow.QUALIFY_FIRST)

    # Profiles are read and judged before any invitation.
    for public_id, verdict in verdicts.items():
        found = lead(campaign, public_id)
        assert (found.status, found.verdict) == (Lead.Status.EVALUATED, verdict)
    assert not Invitation.objects.exists()
    assert CompanyCheck.objects.count() == (2 if spec is WITH_COMPANY else 0)  # Dan costs none

    # The human invites the qualified ones only.
    qualified = campaign.leads.filter(verdict=QUALIFIED)
    services.approve_leads(qualified)
    drain(world)
    invited = {i.lead.public_id for i in Invitation.objects.filter(status="sent")}
    assert invited == {item.public_id for item in qualified}

    accept(world, *invited)
    accepted = campaign.leads.filter(status=Lead.Status.ACCEPTED)
    assert {item.public_id for item in accepted} == invited
    assert not Job.objects.filter(status__in=("pending", "running", "failed")).exists()
