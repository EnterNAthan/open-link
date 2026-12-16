"""Read check on the search pages and the company "People" tab (brick 08)."""

import re
from datetime import timedelta

import pytest
from django.utils import timezone

from openprospect.core.contracts import BlockedError, BlockReason
from openprospect.core.models import CompanyCheck, Lead, Setting
from openprospect.qualify.api import titles_key
from openprospect.search import parse
from openprospect.search.api import page_url
from openprospect.search.handlers import search_page
from openprospect.search.parse import UnreadablePage
from tests.search.conftest import EMPTY_PAGE, SEARCH_URL, people_tab, result_page
from tests.search.test_check_company import FILTERED, LACKS, SPEC, TYPED, run

FIRST_PAGE = page_url(SEARCH_URL, 1)


def broken_names(html: str) -> str:
    """The name is no longer a link: the page changed."""
    return re.sub(r"<p><a [^>]*>(.*?)</a>", r"<p><b>\1</b>", html)


def people(count: int, headline: str = "Developer") -> list[tuple[str, str, str, str]]:
    return [(f"p{n}", f"Person {n}", headline, "Lyon") for n in range(count)]


def misses(account) -> dict[str, str]:
    prefix = f"read_misses:{account.pk}:"
    return {
        s.key.removeprefix(prefix): s.value for s in Setting.objects.filter(key__startswith=prefix)
    }


@pytest.fixture
def source(make_campaign, make_source):
    return make_source(make_campaign())


def search(run_job, browser, source):
    return run_job(
        search_page, browser, source.campaign.account, "search_page", source_id=source.pk
    )


# --- search_page ---


def test_a_broken_name_selector_is_an_error_and_nothing_moves(fake_browser, source, run_job):
    fake_browser.pages[FIRST_PAGE] = broken_names(result_page(people(4)))
    with pytest.raises(UnreadablePage, match="aucun nom lisible"):
        search(run_job, fake_browser, source)

    source.refresh_from_db()
    assert (source.next_page, source.collected_count, source.status) == (1, 0, "pending")
    assert not Lead.objects.exists()
    assert misses(source.campaign.account) == {"search_page": "1"}


def test_a_page_of_anonymous_members_only_is_normal(fake_browser, source, run_job):
    anonymous = [(f"a{n}", "LinkedIn Member", "", "") for n in range(4)]
    fake_browser.pages[FIRST_PAGE] = result_page(anonymous)
    jobs = search(run_job, fake_browser, source)

    assert [job.kind for job in jobs] == ["search_page"]
    source.refresh_from_db()
    assert (source.next_page, source.collected_count) == (2, 0)
    assert misses(source.campaign.account) == {}


def test_names_without_any_headline_are_an_error_from_three_cards(fake_browser, source, run_job):
    fake_browser.pages[FIRST_PAGE] = result_page(people(3, headline=""))
    with pytest.raises(UnreadablePage, match="aucun titre"):
        search(run_job, fake_browser, source)
    source.refresh_from_db()
    assert source.next_page == 1
    assert not Lead.objects.exists()


def test_two_cards_without_headline_are_not_enough_to_doubt(fake_browser, source, run_job):
    fake_browser.pages[FIRST_PAGE] = result_page(people(2, headline=""))
    search(run_job, fake_browser, source)
    assert Lead.objects.count() == 2


def test_three_unreadable_pages_in_a_row_block_with_the_capture_to_redo(
    fake_browser, source, run_job
):
    fake_browser.pages[FIRST_PAGE] = broken_names(result_page(people(4)))
    for _ in range(2):
        with pytest.raises(UnreadablePage):
            search(run_job, fake_browser, source)
    with pytest.raises(BlockedError) as error:
        search(run_job, fake_browser, source)
    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert "`search_results`" in error.value.detail
    source.refresh_from_db()
    assert source.next_page == 1


def test_a_readable_page_resets_the_count(fake_browser, source, run_job):
    broken = broken_names(result_page(people(4)))
    fake_browser.pages[FIRST_PAGE] = broken
    with pytest.raises(UnreadablePage):
        search(run_job, fake_browser, source)
    fake_browser.pages[FIRST_PAGE] = result_page(people(4))
    search(run_job, fake_browser, source)
    assert misses(source.campaign.account) == {"search_page": "0"}


@pytest.mark.usefixtures("both_markups")
@pytest.mark.parametrize("capture", ["search_results", "search_empty", "search_direct"])
def test_real_search_captures_raise_no_false_alarm(fake_browser, source, run_job, capture):
    fake_browser.pages[FIRST_PAGE] = capture
    search(run_job, fake_browser, source)
    assert set(misses(source.campaign.account).values()) <= {"0"}


def test_an_unexpected_address_blocks_at_once(fake_browser, source, run_job):
    fake_browser.pages[FIRST_PAGE] = (
        "<html><body>x<script>history.replaceState(null, '', '/feed/?a=1')</script></body></html>"
    )
    with pytest.raises(BlockedError, match="/feed/") as error:
        search(run_job, fake_browser, source)
    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert "a=1" not in error.value.detail
    source.refresh_from_db()
    assert source.next_page == 1


def test_a_search_with_no_result_still_ends_the_source(fake_browser, source, run_job):
    fake_browser.pages[FIRST_PAGE] = EMPTY_PAGE
    search(run_job, fake_browser, source)
    source.refresh_from_db()
    assert source.status == "done"


# --- check_company ---


@pytest.fixture
def lead_of(make_campaign, make_lead):
    campaign = make_campaign(spec=SPEC)

    def make(n: int) -> Lead:
        return make_lead(campaign, company_url=f"https://www.linkedin.com/company/acme{n}/")

    return make


def company_pages(browser, lead, tab, results):
    people_url = lead.company_url + "people/"
    browser.pages[people_url] = tab
    browser.pages[FILTERED + TYPED] = results
    return people_url


def test_three_technical_failures_forget_their_guesses_then_block(
    fake_browser, lead_of, run_job
):
    old = timezone.now() - timedelta(days=10)
    key = titles_key(LACKS)
    base = "https://www.linkedin.com/company/"
    kept = [
        CompanyCheck.objects.create(
            company_url=base + "old/", titles_key=key, result="unknown", checked_at=old
        ),
        CompanyCheck.objects.create(
            company_url=base + "ok/", titles_key=key, result="found", match_count=2
        ),
    ]
    leads = [lead_of(n) for n in range(3)]
    for lead in leads:
        company_pages(fake_browser, lead, people_tab(FILTERED, label=None), EMPTY_PAGE)

    for lead in leads[:2]:
        run(run_job, fake_browser, lead, "c4")
        check = CompanyCheck.objects.get(company_url=lead.company_url, titles_key=key)
        assert check.result == "unknown"
    with pytest.raises(BlockedError) as error:
        run(run_job, fake_browser, leads[2], "c4")

    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert "`company_people`" in error.value.detail
    # The three guesses of the last days are gone, the older and the real answers stay.
    assert set(CompanyCheck.objects.values_list("pk", flat=True)) == {c.pk for c in kept}


def test_three_unreadable_results_count_as_technical_failures(fake_browser, lead_of, run_job):
    leads = [lead_of(n) for n in range(3)]
    for lead in leads:
        company_pages(fake_browser, lead, people_tab(FILTERED), result_page(people(3, "")))
    for lead in leads[:2]:
        run(run_job, fake_browser, lead, "c4")
    with pytest.raises(BlockedError):
        run(run_job, fake_browser, leads[2], "c4")


def test_three_searches_without_a_matching_title_do_not_block(fake_browser, lead_of, run_job):
    leads = [lead_of(n) for n in range(4)]
    for lead in leads:
        company_pages(fake_browser, lead, people_tab(FILTERED), "company_found")
        run(run_job, fake_browser, lead, "c4")
        key = titles_key(LACKS)
        check = CompanyCheck.objects.get(company_url=lead.company_url, titles_key=key)
        assert (check.result, check.match_count) == ("unknown", 0)  # normal, kept 90 days
    assert misses(leads[0].campaign.account) == {}


def test_a_success_between_failures_resets_the_count(fake_browser, lead_of, run_job):
    leads = [lead_of(n) for n in range(5)]
    broken = people_tab(FILTERED, label=None)
    for n, lead in enumerate(leads):
        tab = people_tab(FILTERED) if n == 2 else broken
        company_pages(fake_browser, lead, tab, "company_none")
        run(run_job, fake_browser, lead, "c4")  # two, a success, two: never three in a row


def test_a_hidden_headcount_is_not_a_failure(fake_browser, lead_of, run_job, monkeypatch):
    monkeypatch.setattr(parse, "READY_TIMEOUT_MS", 50)
    leads = [lead_of(n) for n in range(4)]
    for lead in leads:
        fake_browser.pages[lead.company_url + "people/"] = people_tab(FILTERED, heading="Members")
        run(run_job, fake_browser, lead, "c5")
    assert misses(leads[0].campaign.account) == {}


@pytest.mark.usefixtures("both_markups")
@pytest.mark.parametrize("capture, results", [("company_people", "company_found")])
def test_real_company_captures_raise_no_false_alarm(
    fake_browser, lead_of, run_job, capture, results
):
    lead = lead_of(1)
    company_pages(fake_browser, lead, people_tab(FILTERED, capture=capture), results)
    run(run_job, fake_browser, lead, "c4")
    assert set(misses(lead.campaign.account).values()) <= {"0"}


def test_an_unexpected_company_address_blocks_at_once(fake_browser, lead_of, run_job):
    lead = lead_of(1)
    fake_browser.pages[lead.company_url + "people/"] = (
        "<html><body>x<script>history.replaceState(null, '', '/premium/upsell/')</script>"
        "</body></html>"
    )
    with pytest.raises(BlockedError, match="/premium/upsell/"):
        run(run_job, fake_browser, lead, "c4")
    assert not CompanyCheck.objects.exists()

