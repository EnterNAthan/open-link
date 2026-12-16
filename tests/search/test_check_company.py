from datetime import timedelta

import pytest
from django.utils import timezone

from openprospect.core.contracts import Criterion, NewJob
from openprospect.core.models import CompanyCheck
from openprospect.qualify.api import titles_key
from openprospect.search import parse
from openprospect.search.handlers import check_company
from tests.search.conftest import EMPTY_PAGE, UNREADABLE_PAGE, people_tab, result_page

COMPANY = "https://www.linkedin.com/company/acme/"
PEOPLE_URL = COMPANY + "people/"
# What LinkedIn redirects to, once the titles are typed in the box (company number 1508).
FILTERED = (
    "https://www.linkedin.com/search/results/people/"
    "?origin=COMPANY_PAGE_CANNED_SEARCH&currentCompany=%5B%221508%22%5D&keywords="
)
TYPED = "%22DevOps%22%20OR%20%22SRE%22"  # "DevOps" OR "SRE"

SPEC = {
    "summary": "",
    "criteria": [
        {"id": "c1", "kind": "title", "label": "Poste", "values": ["Developer"], "required": True},
        {
            "id": "c4",
            "kind": "company_lacks_title",
            "label": "Pas de DevOps",
            "values": ["DevOps", "SRE"],
            "required": True,
        },
        {"id": "c5", "kind": "company_size", "label": "Taille", "min": 50, "max": 200},
    ],
}
LACKS = Criterion("c4", "company_lacks_title", "", ["DevOps", "SRE"])
SIZE = Criterion("c5", "company_size", "")


@pytest.fixture
def setup(make_campaign, make_lead):
    def make(**lead_fields):
        campaign = make_campaign(spec=SPEC)
        lead_fields.setdefault("company_url", COMPANY)
        return make_lead(campaign, **lead_fields)

    return make


def run(run_job, browser, lead, criterion_id):
    return run_job(
        check_company,
        browser,
        lead.campaign.account,
        "check_company",
        lead,
        criterion_id=criterion_id,
    )


def stored(criterion=LACKS, company=COMPANY):
    return CompanyCheck.objects.get(company_url=company, titles_key=titles_key(criterion))


def search_pages(browser, results, tab=None):
    """The tab, and the page its box redirects to once the titles are typed."""
    browser.pages[PEOPLE_URL] = tab or people_tab(FILTERED)
    browser.pages[FILTERED + TYPED] = results


def test_title_found_in_a_member_headline(fake_browser, setup, run_job):
    lead = setup()
    search_pages(
        fake_browser,
        result_page(
            [
                ("a", "Ana", "Site Reliability Engineer chez Acme", "Lyon"),
                ("b", "Ben", "Senior SRE at Acme", "Paris"),
                ("c", "Cléa", "Product Manager", "Paris"),
            ]
        ),
    )
    guarded = []
    fake_browser.guard = lambda page: guarded.append(page.url)
    jobs = run(run_job, fake_browser, lead, "c4")

    assert jobs == [NewJob("qualify", lead_id=lead.pk)]
    check = stored()
    assert (check.result, check.match_count, check.member_count) == ("found", 1, 2721)
    assert fake_browser.opened == [PEOPLE_URL]  # the search is typed, never opened by URL
    assert fake_browser.page.url == FILTERED + TYPED
    assert guarded[-1] == FILTERED + TYPED  # the guard looked at the page it read


def test_titles_are_typed_once_with_or(fake_browser, setup, run_job):
    lead = setup()
    search_pages(fake_browser, "company_none")
    run(run_job, fake_browser, lead, "c4")
    assert fake_browser.page.url.endswith("keywords=%22DevOps%22%20OR%20%22SRE%22")


def test_a_title_with_spaces_is_quoted(fake_browser, setup, run_job):
    lead = setup()
    criterion = Criterion("c4", "company_lacks_title", "", ["Site Reliability Engineer", 'Dev"Ops'])
    lead.campaign.scenario.versions.update(
        spec={**SPEC, "criteria": [SPEC["criteria"][0], criterion.to_dict()]}
    )
    typed = "%22Site%20Reliability%20Engineer%22%20OR%20%22DevOps%22"
    fake_browser.pages[PEOPLE_URL] = people_tab(FILTERED)
    fake_browser.pages[FILTERED + typed] = EMPTY_PAGE
    run(run_job, fake_browser, lead, "c4")
    assert fake_browser.page.url == FILTERED + typed


@pytest.mark.usefixtures("both_markups")
def test_empty_search_means_not_found(fake_browser, setup, run_job):
    lead = setup()
    search_pages(fake_browser, "company_none")
    run(run_job, fake_browser, lead, "c4")
    check = stored()
    assert (check.result, check.match_count, check.member_count) == ("not_found", 0, 2721)


@pytest.mark.usefixtures("both_markups")
def test_results_without_a_matching_title_are_unknown(fake_browser, setup, run_job):
    lead = setup()
    search_pages(fake_browser, "company_found")  # anonymised headlines: no title
    run(run_job, fake_browser, lead, "c4")
    check = stored()
    assert (check.result, check.match_count) == ("unknown", 0)


@pytest.mark.usefixtures("both_markups")
def test_the_real_people_tab_capture_has_a_usable_box(fake_browser, setup, run_job):
    lead = setup()
    search_pages(fake_browser, "company_none", people_tab(FILTERED, capture="company_people"))
    run(run_job, fake_browser, lead, "c4")
    assert stored().result == "not_found"


def test_the_box_is_found_in_french(fake_browser, setup, run_job):
    lead = setup()
    label = "Rechercher des membres associés par mot-clé"
    search_pages(fake_browser, "company_none", people_tab(FILTERED, label=label))
    run(run_job, fake_browser, lead, "c4")
    assert stored().result == "not_found"


def test_a_redirect_without_company_filter_is_unknown_even_with_matches(
    fake_browser, setup, run_job
):
    lead = setup()
    unfiltered = "https://www.linkedin.com/search/results/people/?keywords="
    fake_browser.pages[PEOPLE_URL] = people_tab(unfiltered)
    fake_browser.pages[unfiltered + TYPED] = result_page([("a", "Ana", "DevOps Engineer", "Lyon")])
    run(run_job, fake_browser, lead, "c4")
    check = stored()
    assert (check.result, check.match_count) == ("unknown", None)


@pytest.mark.parametrize("filter_value", ["", "%5B%5D", "%5B%22%22%5D"])
def test_an_empty_company_filter_is_unknown(fake_browser, setup, run_job, filter_value):
    lead = setup()
    results = (
        f"https://www.linkedin.com/search/results/people/?currentCompany={filter_value}&keywords="
    )
    fake_browser.pages[PEOPLE_URL] = people_tab(results)
    fake_browser.pages[results + TYPED] = result_page([("a", "Ana", "DevOps Engineer", "Lyon")])
    run(run_job, fake_browser, lead, "c4")
    assert stored().result == "unknown"


def test_a_redirect_to_another_page_is_unknown(fake_browser, setup, run_job):
    lead = setup()
    elsewhere = "https://www.linkedin.com/feed/?currentCompany=%5B%221508%22%5D&keywords="
    fake_browser.pages[PEOPLE_URL] = people_tab(elsewhere)
    fake_browser.pages[elsewhere + TYPED] = result_page([("a", "Ana", "DevOps", "Lyon")])
    run(run_job, fake_browser, lead, "c4")
    assert stored().result == "unknown"


def test_no_redirect_or_no_box_is_unknown(fake_browser, setup, run_job, monkeypatch):
    monkeypatch.setattr(parse, "READY_TIMEOUT_MS", 200)
    lead = setup()
    fake_browser.pages[PEOPLE_URL] = people_tab(FILTERED, label=None)
    run(run_job, fake_browser, lead, "c4")
    assert (stored().result, stored().member_count) == ("unknown", 2721)


def test_typing_that_never_redirects_is_unknown(fake_browser, setup, run_job, monkeypatch):
    monkeypatch.setattr(parse, "READY_TIMEOUT_MS", 200)
    lead = setup()
    fake_browser.pages[PEOPLE_URL] = people_tab(FILTERED).replace("keydown", "never")
    run(run_job, fake_browser, lead, "c4")
    assert stored().result == "unknown"


def test_an_unreadable_results_page_is_unknown_not_an_error(
    fake_browser, setup, run_job, monkeypatch
):
    monkeypatch.setattr(parse, "READY_TIMEOUT_MS", 50)
    lead = setup()
    search_pages(fake_browser, UNREADABLE_PAGE)
    run(run_job, fake_browser, lead, "c4")
    assert stored().result == "unknown"


@pytest.mark.usefixtures("both_markups")
def test_member_count_for_the_size_criterion(fake_browser, setup, run_job):
    lead = setup()
    fake_browser.pages[PEOPLE_URL] = "company_people"
    jobs = run(run_job, fake_browser, lead, "c5")
    assert fake_browser.page.url == PEOPLE_URL  # no typing for the size

    assert jobs == [NewJob("qualify", lead_id=lead.pk)]
    check = stored(SIZE)
    assert (check.result, check.member_count, check.match_count) == ("found", 2721, None)
    assert check.titles_key == ""


@pytest.mark.parametrize(
    ("heading", "count"),
    [
        ("2 721 membres associés", 2721),
        ("48 associated members", 48),
        ("1.2K associated members", None),
        ("many associated members", None),
    ],
)
def test_member_count_formats(fake_browser, setup, run_job, heading, count):
    lead = setup()
    fake_browser.pages[PEOPLE_URL] = (
        f'<main><h2>About us</h2><div><div><h2>{heading}</h2></div></div></main>'
    )
    run(run_job, fake_browser, lead, "c5")
    check = stored(SIZE)
    assert check.member_count == count
    assert check.result == ("found" if count else "unknown")


def test_a_hidden_member_count_is_unknown(fake_browser, setup, run_job, monkeypatch):
    monkeypatch.setattr(parse, "READY_TIMEOUT_MS", 50)
    lead = setup()
    fake_browser.pages[PEOPLE_URL] = UNREADABLE_PAGE
    run(run_job, fake_browser, lead, "c5")
    check = stored(SIZE)
    assert (check.result, check.member_count) == ("unknown", None)


def test_a_recent_check_is_reused_without_navigating(fake_browser, setup, run_job):
    lead = setup()
    CompanyCheck.objects.create(
        company_url=COMPANY,
        titles_key=titles_key(LACKS),
        result="found",
        checked_at=timezone.now() - timedelta(days=89),
    )
    jobs = run(run_job, fake_browser, lead, "c4")

    assert jobs == [NewJob("qualify", lead_id=lead.pk)]
    assert fake_browser.opened == []


def test_an_old_check_is_redone_in_place(fake_browser, setup, run_job):
    lead = setup()
    CompanyCheck.objects.create(
        company_url=COMPANY,
        titles_key=titles_key(LACKS),
        result="found",
        checked_at=timezone.now() - timedelta(days=91),
    )
    search_pages(fake_browser, "company_none")
    run(run_job, fake_browser, lead, "c4")

    assert CompanyCheck.objects.count() == 1
    assert stored().result == "not_found"
    assert timezone.now() - stored().checked_at < timedelta(minutes=1)


def test_the_key_is_the_one_qualify_reads_when_the_url_has_a_suffix(fake_browser, setup, run_job):
    url = COMPANY + "life/"
    lead = setup(company_url=url)
    search_pages(fake_browser, "company_none")
    run(run_job, fake_browser, lead, "c4")
    assert stored(company=url).result == "not_found"  # same string as Lead.company_url


def test_the_company_of_the_profile_is_used_without_a_lead_company(fake_browser, setup, run_job):
    lead = setup(company_url="", profile={"current_position": {"company_url": COMPANY}})
    search_pages(fake_browser, "company_none")
    run(run_job, fake_browser, lead, "c4")
    assert stored().result == "not_found"


@pytest.mark.parametrize("url", ["", "https://example.com/acme", "https://www.linkedin.com/in/x/"])
def test_no_usable_company_page_goes_straight_to_qualify(fake_browser, setup, run_job, url):
    lead = setup(company_url=url)
    jobs = run(run_job, fake_browser, lead, "c4")

    assert jobs == [NewJob("qualify", lead_id=lead.pk)]
    assert fake_browser.opened == []
    assert not CompanyCheck.objects.exists()


def test_a_criterion_that_is_not_about_a_company_is_an_error(fake_browser, setup, run_job):
    lead = setup()
    with pytest.raises(ValueError):
        run(run_job, fake_browser, lead, "c1")
    with pytest.raises(ValueError):
        run(run_job, fake_browser, lead, "missing")
