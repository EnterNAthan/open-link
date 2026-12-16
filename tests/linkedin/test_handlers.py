import random
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import Locator, Page

from openprospect.core import models
from openprospect.core.contracts import BlockedError, BlockReason, SkipLead
from openprospect.core.services import delete_lead, enqueue
from openprospect.linkedin import handlers
from openprospect.linkedin.profile import ProfileParseError
from openprospect.worker.loop import Worker
from tests.fake_browser import TESTDATA
from tests.linkedin.conftest import PROFILE_URL

HOME = "https://www.linkedin.com/"
FEED = "https://www.linkedin.com/feed/"
LOGIN_PAGE = '<html><body><h1>Sign in</h1><input type="password" value="s3cret-pass"></body></html>'


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(handlers, "LOGIN_POLL_SECONDS", 0.05)
    monkeypatch.setattr(handlers, "LOGIN_TIMEOUT_SECONDS", 0.6)
    monkeypatch.setattr(handlers, "PROFILE_WAIT_MS", 400)


def job_for(browser, kind, lead=None):
    return enqueue(browser.account, kind, lead=lead)


# --- login ---


def test_login_waits_for_the_feed_then_connects_the_account(browser, serve, fast):
    browser.account.status = models.Account.Status.DISCONNECTED
    browser.account.save()
    # The user types their credentials: the feed shows 0.25 s after the login page.
    serve(
        HOME,
        LOGIN_PAGE.replace(
            "</body>",
            "<script>setTimeout(() => { document.body.innerHTML = '<h1>Feed</h1>';"
            "history.replaceState(null, '', '/feed/') }, 250)</script></body>",
        ),
    )
    assert handlers.login(job_for(browser, "login"), browser) == []
    account = models.Account.objects.get(pk=browser.account.pk)
    assert account.status == "connected"
    assert account.connected_at is not None


def test_login_with_a_live_session_returns_at_once(browser, serve, fast):
    serve(HOME, "<html><script>history.replaceState(null, '', '/feed/')</script></html>")
    handlers.login(job_for(browser, "login"), browser)
    assert models.Account.objects.get(pk=browser.account.pk).connected_at is not None


def test_login_expires_cleanly_and_never_reads_the_password(browser, serve, fast, monkeypatch):
    reads = []
    for owner in (Page, Locator):
        monkeypatch.setattr(owner, "input_value", lambda *a, **k: reads.append(1))
    browser.account.status = models.Account.Status.DISCONNECTED
    browser.account.save()
    serve(HOME, LOGIN_PAGE)

    assert handlers.login(job_for(browser, "login"), browser) == []

    account = models.Account.objects.get(pk=browser.account.pk)
    assert account.status == "disconnected"
    assert account.connected_at is None
    assert reads == []
    messages = " ".join(models.ActivityLog.objects.values_list("message", flat=True))
    assert "10 minutes" in messages
    assert "s3cret-pass" not in messages


def test_login_to_clear_a_block_leaves_the_account_blocked(browser, serve, fast):
    browser.account.status = models.Account.Status.BLOCKED
    browser.account.block_reason = BlockReason.CAPTCHA
    browser.account.save()
    serve(
        HOME,
        "<html><body><h1>Security verification</h1><script>"
        "setTimeout(() => { document.body.innerHTML = '<h1>Feed</h1>';"
        "history.replaceState(null, '', '/feed/') }, 250)</script></body></html>",
    )
    handlers.login(job_for(browser, "login"), browser)
    account = models.Account.objects.get(pk=browser.account.pk)
    assert account.status == "blocked"
    assert account.block_reason == "captcha"
    assert account.connected_at is not None  # « Reprendre » will make it connected


# --- visit_profile ---


@pytest.fixture
def lead(make_lead, browser):
    return make_lead(
        campaign=None,
        public_id="personne-1",
        profile_url=PROFILE_URL,
        full_name="",
        status=models.Lead.Status.COLLECTED,
    )


def run(browser, lead):
    return handlers.visit_profile(job_for(browser, "visit_profile", lead), browser)


@pytest.mark.usefixtures("both_markups")
def test_visit_profile_extracts_the_lead_and_queues_qualification(browser, serve, lead, fast):
    serve(PROFILE_URL, "profile_connect")
    new_jobs = run(browser, lead)

    assert [(job.kind, job.lead_id) for job in new_jobs] == [("qualify", lead.pk)]
    lead.refresh_from_db()
    assert lead.status == "extracted"
    assert lead.full_name == "Personne 1"
    assert lead.headline == "Texte fictif 21"
    assert lead.company_url == "https://www.linkedin.com/company/entreprise-1/"
    assert lead.profile["connection"] == "none"
    assert lead.profile["experiences"]


def test_visit_profile_reads_the_new_markup(browser, serve, lead, fast):
    serve(PROFILE_URL, "profile_direct")
    new_jobs = run(browser, lead)

    assert [job.kind for job in new_jobs] == ["qualify"]
    lead.refresh_from_db()
    assert (lead.status, lead.full_name) == ("extracted", "Personne 38")
    assert lead.company_url == "https://www.linkedin.com/company/entreprise-3/"


def test_visit_profile_missing_page_is_skipped(browser, serve, lead, fast):
    serve(PROFILE_URL, "<html><body><h1>This page doesn't exist</h1></body></html>")
    with pytest.raises(SkipLead, match="introuvable"):
        run(browser, lead)


def test_visit_profile_unreadable_page_is_an_error_not_a_skip(browser, serve, lead, fast):
    serve(PROFILE_URL, "<html><body><h1>Something else</h1></body></html>")
    with pytest.raises(ProfileParseError):
        run(browser, lead)


@pytest.mark.usefixtures("both_markups")
@pytest.mark.parametrize(
    ("capture", "reason"),
    [("profile_connected", "relation"), ("profile_pending", "attente")],
)
def test_visit_profile_skips_people_already_in_touch(browser, serve, lead, fast, capture, reason):
    serve(PROFILE_URL, capture)
    with pytest.raises(SkipLead, match=reason):
        run(browser, lead)
    lead.refresh_from_db()
    assert lead.status == "collected"
    assert lead.profile == {}


def redirected(new_id):
    page = (TESTDATA / "profile_connect.html").read_text(encoding="utf-8")
    return page.replace(
        "</body>", f"<script>history.replaceState(null, '', '/in/{new_id}/')</script></body>"
    )


def test_visit_profile_follows_a_renamed_identifier(browser, serve, lead, fast):
    serve(PROFILE_URL, redirected("nouveau-nom"))
    run(browser, lead)
    lead.refresh_from_db()
    assert lead.public_id == "nouveau-nom"
    assert lead.profile_url == "https://www.linkedin.com/in/nouveau-nom/"
    assert lead.status == "extracted"


def test_visit_profile_skips_a_redirect_to_a_known_person(browser, serve, lead, make_lead, fast):
    make_lead(campaign=lead.campaign, public_id="deja-la")
    serve(PROFILE_URL, redirected("Deja-La"))
    with pytest.raises(SkipLead, match="Doublon"):
        run(browser, lead)
    lead.refresh_from_db()
    assert lead.public_id == "personne-1"


def test_visit_profile_skips_a_redirect_to_a_deleted_person(
    browser, serve, lead, make_lead, fast
):
    delete_lead(make_lead(public_id="supprime"))
    serve(PROFILE_URL, redirected("supprime"))
    with pytest.raises(SkipLead, match="supprimée"):
        run(browser, lead)


def test_visit_profile_does_not_revive_a_lead_rejected_meanwhile(browser, serve, lead, fast):
    serve(PROFILE_URL, "profile_connect")
    job = job_for(browser, "visit_profile", lead)
    models.Lead.objects.filter(pk=lead.pk).update(status="skipped")
    handlers.visit_profile(job, browser)
    lead.refresh_from_db()
    assert lead.status == "skipped"
    assert lead.profile == {}


def test_visit_profile_stops_on_a_block(browser, serve, lead, fast):
    serve(PROFILE_URL, "<html><body><h1>Your account has been restricted</h1></body></html>")
    with pytest.raises(BlockedError):
        run(browser, lead)


# --- with the real worker ---


@pytest.fixture
def worker(browser):
    paris = ZoneInfo("Europe/Paris")
    clock = lambda: datetime(2027, 1, 4, 10, tzinfo=paris)  # a Monday  # noqa: E731
    return Worker(lambda account: browser, clock=clock, rng=random.Random(1))


def test_worker_runs_visit_profile_then_qualify_is_queued(browser, serve, lead, worker, fast):
    serve(PROFILE_URL, "profile_connect")
    enqueue(browser.account, "visit_profile", lead=lead)
    assert worker.tick()
    lead.refresh_from_db()
    assert lead.status == "extracted"
    assert models.Job.objects.filter(kind="qualify", lead=lead).exists()
    assert models.ActionLog.objects.filter(action="profile_view").count() == 1


def test_worker_blocks_the_account_on_a_captcha(browser, serve, lead, worker, fast):
    serve(PROFILE_URL, "<html><body><h1>Security verification</h1></body></html>")
    enqueue(browser.account, "visit_profile", lead=lead)
    worker.tick()
    account = models.Account.objects.get(pk=browser.account.pk)
    assert account.status == "blocked"
    assert account.block_reason == "captcha"
    assert models.Job.objects.get(kind="visit_profile").status == "pending"
