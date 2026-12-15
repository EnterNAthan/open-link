import random
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.management import CommandError, call_command

from openprospect.core.contracts import (
    BlockedError,
    BlockReason,
    NewJob,
    SearchLimitReached,
    SkipLead,
)
from openprospect.core.models import ActionLog, Invitation, Job, Lead, Source
from openprospect.core.services import approve_lead, enqueue, resume_account
from openprospect.limits.api import next_monthly_reset, record
from openprospect.worker import loop
from openprospect.worker.lock import worker_lock

PARIS = ZoneInfo("Europe/Paris")
START = datetime(2027, 1, 4, 9, tzinfo=PARIS)  # a Monday


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def wait(self, **delta):
        self.now += timedelta(**delta)


class StubBrowser:
    closed = False

    def close(self):
        self.closed = True


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def handlers(monkeypatch):
    """Fake handlers: handlers[kind] = callable(job). Every call is kept in .calls."""

    class Handlers(dict):
        calls: list[str] = []

        def get(self, kind):
            def handler(job, browser):
                self.calls.append(kind)
                return (self[kind](job) if kind in self else None) or []

            return handler

    fakes = Handlers()
    fakes.calls = []
    monkeypatch.setattr(loop, "get_handler", fakes.get)
    return fakes


@pytest.fixture
def browsers():
    return []


@pytest.fixture
def worker(clock, browsers, handlers):
    def open_browser(account):
        browsers.append(StubBrowser())
        return browsers[-1]

    return loop.Worker(open_browser, clock=clock, rng=random.Random(1))


@pytest.fixture
def account(make_account):
    return make_account(warmup=False, connected_at=START)


@pytest.fixture
def campaign(make_campaign, account):
    return make_campaign(account=account)


def raising(error):
    def handler(job):
        raise error

    return handler


def queue(account, kind, clock, **fields):
    return enqueue(account, kind, run_after=clock.now, **fields)


def next_job(worker, clock):
    """Let the delay between two actions pass, then run one job."""
    clock.wait(minutes=31)
    return worker.tick()


def test_priority(worker, account, campaign, make_lead, clock, handlers):
    lead = make_lead(campaign=campaign)
    source = Source.objects.create(campaign=campaign, label="s", search_url="https://x.test/")
    queue(account, "check_acceptances", clock)
    queue(account, "search_page", clock, payload={"source_id": source.pk})
    for kind in ("visit_profile", "check_company", "send_invite", "qualify"):
        queue(account, kind, clock, lead=lead)
    queue(account, "login", clock)
    while worker.tick():
        clock.wait(minutes=4)
    assert handlers.calls == list(loop.PRIORITY)


def test_actions_are_recorded_except_invite(worker, account, clock):
    queue(account, "send_invite", clock)
    queue(account, "check_company", clock)
    next_job(worker, clock)
    next_job(worker, clock)
    assert Counter(ActionLog.objects.values_list("action", flat=True)) == {
        "profile_view": 2,
        "company_check": 1,
    }


def test_delay_between_browser_jobs_but_not_for_qualify(worker, account, clock, handlers):
    queue(account, "visit_profile", clock)
    queue(account, "check_company", clock)
    assert worker.tick()
    clock.wait(seconds=44)
    assert not worker.tick()
    queue(account, "qualify", clock)
    assert worker.tick()
    clock.wait(seconds=200)
    assert worker.tick()
    assert handlers.calls == ["check_company", "qualify", "visit_profile"]


def test_returned_jobs_are_created_even_with_the_same_payload(worker, account, clock, handlers):
    handlers["search_page"] = lambda job: [NewJob("search_page", payload={"source_id": 1})]
    first = queue(account, "search_page", clock, payload={"source_id": 1})
    worker.tick()
    first.refresh_from_db()
    assert first.status == "done"
    assert Job.objects.filter(status="pending", kind="search_page").count() == 1


def test_paused_campaign_is_ignored(worker, account, campaign, make_lead, clock, handlers):
    queue(account, "visit_profile", clock, lead=make_lead(campaign=campaign))
    campaign.status = "paused"
    campaign.save()
    assert not worker.tick()


def test_search_waits_while_100_leads_are_waiting(
    worker, account, campaign, make_lead, clock, handlers
):
    source = Source.objects.create(campaign=campaign, label="s", search_url="https://x.test/")
    leads = [make_lead(campaign=campaign) for _ in range(100)]
    queue(account, "search_page", clock, payload={"source_id": source.pk})
    assert not worker.tick()
    Lead.objects.filter(pk=leads[0].pk).update(status="invited")
    assert worker.tick()
    assert handlers.calls == ["search_page"]


def test_nothing_runs_after_a_block_until_resume(
    worker, account, clock, handlers, browsers
):
    handlers["visit_profile"] = raising(BlockedError(BlockReason.CAPTCHA))
    job = queue(account, "visit_profile", clock)
    queue(account, "check_acceptances", clock)
    worker.tick()
    account.refresh_from_db()
    job.refresh_from_db()
    assert (account.status, job.status, job.attempts) == ("blocked", "pending", 0)
    assert browsers[0].closed
    for _ in range(20):
        clock.wait(minutes=4)
        assert not worker.tick()
    assert handlers.calls == ["visit_profile"]

    del handlers["visit_profile"]
    resume_account(account)
    assert next_job(worker, clock)


def test_login_that_blocks_is_not_relaunched(worker, account, clock, handlers):
    handlers["login"] = raising(BlockedError(BlockReason.CHECKPOINT))
    job = queue(account, "login", clock)
    worker.tick()
    job.refresh_from_db()
    assert job.status == "failed"
    assert not next_job(worker, clock)


def test_monthly_limit_requeues_without_counting_a_try(worker, account, clock, handlers):
    handlers["search_page"] = raising(SearchLimitReached())
    job = queue(account, "search_page", clock, payload={"source_id": 1})
    worker.tick()
    account.refresh_from_db()
    job.refresh_from_db()
    assert (job.status, job.attempts, account.status) == ("pending", 0, "connected")
    assert account.search_paused_until == next_monthly_reset(clock.now)


def test_monthly_limit_during_an_invitation_blocks(worker, account, clock, handlers):
    handlers["send_invite"] = raising(SearchLimitReached())
    queue(account, "send_invite", clock)
    worker.tick()
    account.refresh_from_db()
    assert (account.status, account.block_reason) == ("blocked", "restricted")


def test_skipped_lead(worker, account, campaign, make_lead, clock, handlers):
    lead = make_lead(campaign=campaign)
    approve_lead(lead, by_human=True)
    handlers["send_invite"] = raising(SkipLead("déjà en relation"))
    Job.objects.update(run_after=clock.now)
    worker.tick()
    lead.refresh_from_db()
    assert (lead.status, lead.status_reason) == ("skipped", "déjà en relation")
    assert Job.objects.get().status == "done"
    assert not Invitation.objects.exists()


def test_three_attempts_then_failed(worker, account, clock, handlers):
    handlers["visit_profile"] = raising(RuntimeError("boom"))
    job = queue(account, "visit_profile", clock)
    worker.tick()
    job.refresh_from_db()
    assert job.run_after == clock.now + timedelta(minutes=5)
    handlers["qualify"] = lambda job: []
    for _ in range(2):
        # A success in between: the errors are no longer consecutive.
        queue(account, "qualify", clock)
        assert worker.tick()
        assert next_job(worker, clock)
    job.refresh_from_db()
    account.refresh_from_db()
    assert (job.status, job.attempts, account.status) == ("failed", 3, "connected")


def test_three_consecutive_errors_block(worker, account, clock, handlers):
    handlers["visit_profile"] = handlers["check_company"] = raising(RuntimeError("boom"))
    queue(account, "visit_profile", clock)
    queue(account, "check_company", clock)
    for _ in range(3):
        next_job(worker, clock)
    account.refresh_from_db()
    assert (account.status, account.block_reason) == ("blocked", "repeated_errors")
    assert not next_job(worker, clock)


def test_recovery_after_a_crash(worker, account, clock, handlers):
    invite = queue(account, "send_invite", clock)
    login = queue(account, "login", clock)
    Job.objects.update(status="running")
    loop.recover()
    invite.refresh_from_db()
    login.refresh_from_db()
    assert (invite.status, login.status) == ("pending", "failed")


def test_interrupted_job_stays_running(worker, account, clock, handlers):
    handlers["visit_profile"] = raising(KeyboardInterrupt())
    job = queue(account, "visit_profile", clock)
    with pytest.raises(KeyboardInterrupt):
        worker.tick()
    job.refresh_from_db()
    assert job.status == "running"


def test_browser_closes_after_10_idle_minutes(worker, account, clock, browsers):
    queue(account, "visit_profile", clock)
    worker.tick()
    clock.wait(minutes=9)
    worker.tick()
    assert not browsers[0].closed
    clock.wait(minutes=1)
    worker.tick()
    assert browsers[0].closed


def test_acceptances_checked_once_a_day(worker, account, campaign, make_lead, clock, handlers):
    Invitation.objects.create(lead=make_lead(campaign=campaign), account=account, status="sent")
    for _ in range(5):
        next_job(worker, clock)
    assert handlers.calls == ["check_acceptances"]
    clock.now = START + timedelta(days=1)
    worker.tick()
    assert handlers.calls == ["check_acceptances"] * 2


def test_second_worker_refuses_to_start(settings, tmp_path):
    settings.DATA_DIR = tmp_path
    with worker_lock(tmp_path / "worker.lock"):
        with pytest.raises(CommandError, match="déjà"):
            call_command("run_worker")


def test_30_days_never_exceed_a_cap(worker, account, campaign, clock, handlers):
    source = Source.objects.create(campaign=campaign, label="s", search_url="https://x.test/")
    handlers["send_invite"] = lambda job: record(job.account, "invite", clock.now)
    wanted = {
        "send_invite": {},
        "visit_profile": {},
        "check_company": {},
        "search_page": {"source_id": source.pk},
    }
    end = START + timedelta(days=30)
    turn = 0
    while clock.now < end:
        # An endless queue, rotating so that every kind gets its turn.
        kind = list(wanted)[turn % len(wanted)]
        Job.objects.filter(status="pending").delete()
        queue(account, kind, clock, payload=wanted[kind])
        turn += 1
        worker.tick()
        clock.wait(minutes=4)

    actions = list(ActionLog.objects.values_list("action", "at"))
    days = Counter((action, at.astimezone(PARIS).date()) for action, at in actions)
    caps = {"invite": 25, "profile_view": 80, "search_page": 10, "company_check": 20}
    assert all(count <= caps[action] for (action, _), count in days.items())
    for action, at in actions:
        local = at.astimezone(PARIS)
        assert local.weekday() < 5
        assert 9 <= local.hour < 12 or 14 <= local.hour < 18
        week = [a for n, a in actions if n == "invite" and at - timedelta(days=7) < a <= at]
        assert len(week) <= 100
        if action in ("profile_view", "search_page"):
            hour = [
                a
                for n, a in actions
                if n in ("profile_view", "search_page") and at - timedelta(hours=1) < a <= at
            ]
            assert len(hour) <= 12
    # The simulation did push against the weekly cap.
    assert sum(1 for action, _ in actions if action == "invite") > 300
