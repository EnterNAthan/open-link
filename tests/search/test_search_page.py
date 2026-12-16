import pytest

from openprospect.core import services
from openprospect.core.contracts import NewJob
from openprospect.core.models import Campaign, Invitation, Job, Lead, Source
from openprospect.search import parse
from openprospect.search.api import page_url
from openprospect.search.handlers import search_page
from tests.search.conftest import EMPTY_PAGE, SEARCH_URL, UNREADABLE_PAGE, result_page

EXCLUDES_SPEC = {
    "summary": "",
    "criteria": [
        {"id": "c1", "kind": "title", "label": "Poste", "values": ["Developer"], "required": True},
        {
            "id": "c2",
            "kind": "profile_excludes",
            "label": "Pas de freelance",
            "values": ["freelance"],
            "required": True,
        },
    ],
}


def people(first: int, last: int) -> list[tuple[str, str, str, str]]:
    return [(f"p{n}", f"Person {n}", "Developer", "Lyon") for n in range(first, last + 1)]


@pytest.fixture
def setup(make_campaign, make_source):
    def make(browser, pages=None, **campaign_fields):
        campaign = make_campaign(**campaign_fields)
        source = make_source(campaign)
        browser.pages.update(
            {page_url(SEARCH_URL, number): html for number, html in (pages or {}).items()}
        )
        return campaign, source

    return make


def run(run_job, browser, source):
    return run_job(
        search_page, browser, source.campaign.account, "search_page", source_id=source.pk
    )


@pytest.mark.usefixtures("both_markups")
def test_capture_page_creates_the_leads_and_asks_for_the_next_page(fake_browser, setup, run_job):
    campaign, source = setup(fake_browser, {1: "search_results"})
    jobs = run(run_job, fake_browser, source)

    assert jobs == [NewJob("search_page", payload={"source_id": source.pk})]
    assert campaign.leads.count() == 10
    lead = campaign.leads.get(public_id="personne-1")
    assert (lead.full_name, lead.source, lead.status) == (
        "Personne 3",
        source,
        Lead.Status.COLLECTED,
    )
    assert lead.profile_url == "https://www.linkedin.com/in/personne-1/"
    source.refresh_from_db()
    assert (source.next_page, source.collected_count) == (2, 10)
    assert source.status == Source.Status.RUNNING


def test_invite_first_manual_collects_without_any_lead_job(fake_browser, setup, run_job):
    campaign, source = setup(
        fake_browser,
        {1: "search_results"},
        flow=Campaign.Flow.INVITE_FIRST,
        invite_mode=Campaign.InviteMode.MANUAL,
    )
    jobs = run(run_job, fake_browser, source)
    assert [job.kind for job in jobs] == ["search_page"]
    assert not Job.objects.filter(kind="send_invite").exists()


def test_invite_first_auto_approves_every_collected_lead(fake_browser, setup, run_job):
    campaign, source = setup(
        fake_browser,
        {1: "search_results"},
        flow=Campaign.Flow.INVITE_FIRST,
        invite_mode=Campaign.InviteMode.AUTO,
    )
    jobs = run(run_job, fake_browser, source)

    assert [job.kind for job in jobs] == ["search_page"]
    assert Job.objects.filter(kind="send_invite").count() == 10
    assert Invitation.objects.count() == 10
    assert not campaign.leads.exclude(status=Lead.Status.INVITE_QUEUED).exists()


def test_qualify_first_visits_every_collected_lead(fake_browser, setup, run_job):
    campaign, source = setup(
        fake_browser,
        {1: "search_results"},
        flow=Campaign.Flow.QUALIFY_FIRST,
        invite_mode=Campaign.InviteMode.AUTO,
    )
    jobs = run(run_job, fake_browser, source)

    visits = [job for job in jobs if job.kind == "visit_profile"]
    assert {job.lead_id for job in visits} == set(campaign.leads.values_list("pk", flat=True))
    assert len(visits) == 10
    assert not Job.objects.filter(kind="send_invite").exists()  # only after qualification


def test_prescreen_refusals_are_skipped_and_not_visited(fake_browser, setup, run_job):
    campaign, source = setup(
        fake_browser,
        {
            1: result_page(
                [
                    ("staff", "Staff Person", "Developer", "Lyon, France"),
                    ("freelance", "Free Person", "Freelance Developer", "Paris, France"),
                ]
            )
        },
        spec=EXCLUDES_SPEC,
        flow=Campaign.Flow.QUALIFY_FIRST,
    )
    jobs = run(run_job, fake_browser, source)

    assert campaign.leads.get(public_id="freelance").status == Lead.Status.SKIPPED
    assert "Pré-tri" in campaign.leads.get(public_id="freelance").status_reason
    assert campaign.leads.get(public_id="staff").status == Lead.Status.COLLECTED
    assert [(j.kind, j.lead_id) for j in jobs if j.kind == "visit_profile"] == [
        ("visit_profile", campaign.leads.get(public_id="staff").pk)
    ]
    # Refused people still count: they were read, and the cap bounds the reading.
    source.refresh_from_db()
    assert source.collected_count == 2


def test_excluded_invited_and_known_people_are_ignored(
    fake_browser, setup, run_job, make_lead, make_campaign
):
    campaign, source = setup(fake_browser, {1: result_page(people(1, 4))})
    make_lead(campaign, public_id="p1")  # already in this campaign
    other = make_campaign(account=campaign.account)
    invited = make_lead(other, public_id="p2")
    Invitation.objects.create(lead=invited, account=campaign.account, status=Invitation.Status.SENT)
    erased = make_lead(other, public_id="P3")
    services.delete_lead(erased)

    run(run_job, fake_browser, source)

    assert sorted(campaign.leads.values_list("public_id", flat=True)) == ["p1", "p4"]
    source.refresh_from_db()
    assert source.collected_count == 1


def test_running_the_same_page_twice_creates_no_duplicate(fake_browser, setup, run_job):
    campaign, source = setup(fake_browser, {1: "search_results"})
    run(run_job, fake_browser, source)
    Source.objects.filter(pk=source.pk).update(next_page=1)

    run(run_job, fake_browser, source)

    assert campaign.leads.count() == 10
    source.refresh_from_db()
    assert source.collected_count == 10


def test_the_same_person_twice_on_a_page_is_collected_once(fake_browser, setup, run_job):
    campaign, source = setup(fake_browser, {1: result_page(people(1, 2) + people(2, 3))})
    run(run_job, fake_browser, source)
    assert campaign.leads.count() == 3


def test_later_pages_use_the_page_parameter(fake_browser, setup, run_job):
    _, source = setup(fake_browser, {2: result_page(people(1, 2))})
    Source.objects.filter(pk=source.pk).update(next_page=2)
    source.refresh_from_db()
    run(run_job, fake_browser, source)
    assert fake_browser.opened == [page_url(SEARCH_URL, 2)]
    assert "page=2" in fake_browser.opened[0]


def test_the_source_stops_at_its_cap(fake_browser, setup, run_job, make_source):
    campaign, source = setup(fake_browser, {1: result_page(people(1, 6))})
    Source.objects.filter(pk=source.pk).update(max_profiles=4)
    source.refresh_from_db()
    jobs = run(run_job, fake_browser, source)

    assert campaign.leads.count() == 4
    assert jobs == []
    source.refresh_from_db()
    assert source.status == Source.Status.DONE


def test_empty_results_finish_the_source(fake_browser, setup, run_job):
    campaign, source = setup(fake_browser, {1: "search_empty"})
    jobs = run(run_job, fake_browser, source)

    assert jobs == []
    assert campaign.leads.count() == 0
    source.refresh_from_db()
    assert source.status == Source.Status.DONE


def test_an_unreadable_page_is_an_error_and_changes_nothing(
    fake_browser, setup, run_job, monkeypatch
):
    monkeypatch.setattr(parse, "READY_TIMEOUT_MS", 50)
    campaign, source = setup(fake_browser, {1: UNREADABLE_PAGE})

    with pytest.raises(parse.UnreadablePage):
        run(run_job, fake_browser, source)

    source.refresh_from_db()
    assert (source.status, source.next_page, source.collected_count) == (
        Source.Status.PENDING,
        1,
        0,
    )
    assert campaign.leads.count() == 0


def test_a_page_of_anonymous_people_is_not_the_end(fake_browser, setup, run_job):
    _, source = setup(
        fake_browser, {1: result_page([("x", "LinkedIn Member", "Developer", "Lyon")])}
    )
    jobs = run(run_job, fake_browser, source)

    assert [job.kind for job in jobs] == ["search_page"]
    source.refresh_from_db()
    assert (source.status, source.next_page) == (Source.Status.RUNNING, 2)


def test_a_finished_source_does_not_navigate(fake_browser, setup, run_job):
    _, source = setup(fake_browser, {1: "search_results"})
    Source.objects.filter(pk=source.pk).update(status=Source.Status.DONE)
    source.refresh_from_db()

    assert run(run_job, fake_browser, source) == []
    assert fake_browser.opened == []


def test_the_next_source_starts_when_the_first_ends_and_a_paused_one_is_skipped(
    fake_browser, setup, run_job, make_source
):
    campaign, first = setup(fake_browser, {1: EMPTY_PAGE})
    Source.objects.filter(pk=first.pk).update(position=1)
    paused = make_source(campaign, label="Paused", position=2, status=Source.Status.PAUSED)
    already = make_source(campaign, label="Done", position=3, status=Source.Status.DONE)
    third = make_source(campaign, label="Third", position=4)
    first.refresh_from_db()

    jobs = run(run_job, fake_browser, first)

    assert jobs == [NewJob("search_page", payload={"source_id": third.pk})]
    assert paused.status == Source.Status.PAUSED and already.status == Source.Status.DONE


def test_a_three_page_source_ends_with_the_right_leads(fake_browser, setup, run_job):
    campaign, source = setup(
        fake_browser,
        {1: result_page(people(1, 3)), 2: result_page(people(4, 6)), 3: EMPTY_PAGE},
        flow=Campaign.Flow.QUALIFY_FIRST,
    )
    jobs = [NewJob("search_page", payload={"source_id": source.pk})]
    visited = []
    while jobs:
        job = jobs.pop(0)
        if job.kind == "search_page":
            jobs += run(run_job, fake_browser, source)
        else:
            visited.append(job)

    assert sorted(campaign.leads.values_list("public_id", flat=True)) == [
        f"p{n}" for n in range(1, 7)
    ]
    assert all(lead.source == source for lead in campaign.leads.all())
    assert len(visited) == 6
    assert len(fake_browser.opened) == 3
    source.refresh_from_db()
    assert (source.status, source.next_page, source.collected_count) == (
        Source.Status.DONE,
        4,
        6,
    )


def test_public_id_is_stored_decoded(fake_browser, setup, run_job):
    campaign, source = setup(
        fake_browser, {1: result_page([("andr%C3%A9-test", "André", "Developer", "Lyon")])}
    )
    run(run_job, fake_browser, source)
    lead = campaign.leads.get()
    assert lead.public_id == "andré-test"
    assert lead.profile_url == "https://www.linkedin.com/in/andr%C3%A9-test/"


def test_a_deleted_source_ends_the_job_without_opening_anything(fake_browser, setup, run_job):
    campaign, source = setup(fake_browser, {1: "search_results"})
    job = services.enqueue(campaign.account, "search_page", payload={"source_id": source.pk})
    source.delete()
    assert search_page(job, fake_browser) == []
    assert fake_browser.opened == []


def test_a_source_deleted_while_its_page_is_read_ends_the_job(fake_browser, setup, run_job):
    campaign, source = setup(fake_browser, {1: "search_results"})
    fake_browser.read = lambda: Source.objects.filter(pk=source.pk).delete()
    assert run(run_job, fake_browser, source) == []
    assert not Lead.objects.exists()
