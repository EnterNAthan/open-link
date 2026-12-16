"""Read check: an element missing several times in a row means LinkedIn changed the page."""

import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from openprospect.core import models
from openprospect.core.contracts import BlockedError, BlockReason, SkipLead
from openprospect.core.services import enqueue, resume_account
from openprospect.linkedin import handlers, readcheck
from openprospect.worker.loop import Worker
from tests.linkedin.conftest import PROFILE_URL

# A profile page that reads fine but has no experience section.
NO_EXPERIENCE = """<html><body><main><section>
<h2>Jean Test</h2><p>Developer chez Acme</p><p>Lyon</p>
<p><a href="/in/jean-test/">Contact info</a></p></section></main></body></html>"""
# The same page with no text under the name.
NO_HEADLINE = NO_EXPERIENCE.replace("<p>Developer chez Acme</p><p>Lyon</p>", "")


def misses(account) -> dict[str, str]:
    prefix = f"read_misses:{account.pk}:"
    settings = models.Setting.objects.filter(key__startswith=prefix)
    return {s.key.removeprefix(prefix): s.value for s in settings}


# --- the counter ---


def test_two_misses_a_success_two_misses_never_block(make_account):
    account = make_account()
    for ok in (False, False, True, False, False):
        readcheck.seen(account, "profile_experience", ok)
    assert misses(account) == {"profile_experience": "2"}


def test_three_misses_in_a_row_block_and_name_the_capture_to_redo(make_account):
    account = make_account()
    readcheck.seen(account, "search_page", False)
    readcheck.seen(account, "search_page", False)
    with pytest.raises(BlockedError) as error:
        readcheck.seen(account, "search_page", False)
    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert "`search_results`" in error.value.detail
    assert "3 pages de suite" in error.value.detail
    assert misses(account) == {"search_page": "0"}  # a resumed account starts afresh


def test_the_counter_is_stored_so_a_restart_keeps_it(make_account):
    account = make_account()
    readcheck.seen(account, "connections", False)
    readcheck.seen(account, "connections", False)
    # A new worker process has nothing in memory: only the database remains.
    assert misses(account) == {"connections": "2"}
    with pytest.raises(BlockedError):
        readcheck.seen(account, "connections", False)


def test_elements_and_accounts_count_apart(make_account):
    account, other = make_account(label="A"), make_account(label="B")
    for _ in range(2):
        readcheck.seen(account, "profile_experience", False)
        readcheck.seen(account, "profile_headline", False)
        readcheck.seen(other, "profile_experience", False)
    assert misses(account) == {"profile_experience": "2", "profile_headline": "2"}
    with pytest.raises(BlockedError, match="profile_connect"):
        readcheck.seen(account, "profile_headline", False)
    assert misses(account)["profile_experience"] == "2"


def test_every_element_names_an_existing_capture():
    from tests.fake_browser import TESTDATA

    for element in readcheck.ELEMENTS.values():
        assert (TESTDATA / f"{element.capture}.html").exists()


# --- the address ---


@pytest.fixture
def lead(make_lead, make_campaign, browser):
    campaign = make_campaign(account=browser.account)
    return make_lead(campaign, public_id="personne-1", profile_url=PROFILE_URL, full_name="")


def run(browser, lead):
    return handlers.visit_profile(enqueue(browser.account, "visit_profile", lead=lead), browser)


@pytest.fixture(autouse=True)
def _short_wait(monkeypatch):
    monkeypatch.setattr(handlers, "PROFILE_WAIT_MS", 400)


def test_an_unexpected_address_blocks_at_once_without_the_parameters(browser, serve, lead):
    serve(PROFILE_URL, "<html><body>x<script>history.replaceState(null, '', '/legal/x?id=7')"
          "</script></body></html>")
    with pytest.raises(BlockedError) as error:
        run(browser, lead)
    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert "/legal/x" in error.value.detail
    assert "id=7" not in error.value.detail


def test_a_missing_profile_address_is_a_skip_not_a_block(browser, serve, lead):
    serve(PROFILE_URL, "<html><body>x<script>history.replaceState(null, '', '/404/')"
          "</script></body></html>")
    with pytest.raises(SkipLead, match="introuvable"):
        run(browser, lead)


# --- the profile ---


def test_third_profile_without_experience_is_not_saved_and_blocks(
    browser, serve, make_lead, make_campaign
):
    campaign = make_campaign(account=browser.account)
    leads = []
    for n in range(3):
        url = f"https://www.linkedin.com/in/p{n}/"
        leads.append(make_lead(campaign, public_id=f"p{n}", profile_url=url, full_name=""))
        serve(url, NO_EXPERIENCE)

    assert [job.kind for job in run(browser, leads[0])] == ["qualify"]
    run(browser, leads[1])
    with pytest.raises(BlockedError, match="Expériences illisibles sur 3 profils"):
        run(browser, leads[2])

    leads[2].refresh_from_db()
    assert leads[2].profile == {}
    assert leads[2].status == "collected"
    assert "Jean Test" not in str(models.ActivityLog.objects.values_list("message", flat=True))


def test_third_profile_without_headline_blocks(browser, serve, make_lead, make_campaign):
    campaign = make_campaign(account=browser.account)
    key = f"read_misses:{browser.account.pk}:profile_headline"
    models.Setting.objects.create(key=key, value="2")
    url = "https://www.linkedin.com/in/p0/"
    lead = make_lead(campaign, public_id="p0", profile_url=url, full_name="")
    serve(url, NO_HEADLINE)
    with pytest.raises(BlockedError, match="Titre du profil illisible"):
        run(browser, lead)


@pytest.mark.parametrize(
    "capture", ["profile_connect", "profile_more", "profile_pending", "profile_connected"]
)
def test_real_profile_captures_raise_no_false_alarm(browser, serve, lead, capture):
    serve(PROFILE_URL, capture)
    try:
        run(browser, lead)
    except SkipLead:
        pass  # connected or pending: not a read problem
    assert set(misses(browser.account).values()) <= {"0"}


# --- with the real worker ---


def test_after_resume_the_blocked_job_runs_again(browser, serve, lead):
    paris = ZoneInfo("Europe/Paris")
    now = [datetime(2027, 1, 4, 10, tzinfo=paris)]  # a Monday
    worker = Worker(lambda account: browser, clock=lambda: now[0], rng=random.Random(1))
    models.Setting.objects.create(
        key=f"read_misses:{browser.account.pk}:profile_experience", value="2"
    )
    models.Account.objects.filter(pk=browser.account.pk).update(connected_at=now[0])
    serve(PROFILE_URL, NO_EXPERIENCE)
    enqueue(browser.account, "visit_profile", lead=lead)

    assert worker.tick()
    account = models.Account.objects.get(pk=browser.account.pk)
    assert (account.status, account.block_reason) == ("blocked", "page_changed")
    assert "profile_connect" in models.ActivityLog.objects.filter(level="alert").first().message
    assert models.Job.objects.get(kind="visit_profile").status == "pending"

    # The page is repaired (here: the capture reads fine), the user clicks « Reprendre ».
    serve(PROFILE_URL, "profile_connect")
    resume_account(account)
    now[0] += timedelta(hours=1)
    assert worker.tick()
    assert models.Job.objects.get(kind="visit_profile").status == "done"
    lead.refresh_from_db()
    assert lead.status == "extracted"
