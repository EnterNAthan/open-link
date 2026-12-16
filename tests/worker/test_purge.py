"""Retention: leads older than the retention period are erased every day, except `keep`."""

import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from openprospect.core.models import ActivityLog, Exclusion, Invitation, Job, Lead, Qualification
from openprospect.core.services import approve_lead, log_activity, purge_old_leads, set_verdict
from openprospect.worker.loop import Worker

NOW = datetime(2027, 6, 1, 10, tzinfo=ZoneInfo("Europe/Paris"))


@pytest.fixture
def old_lead(make_lead):
    def make(days: int, **fields):
        lead = make_lead(**fields)
        Lead.objects.filter(pk=lead.pk).update(collected_at=NOW - timedelta(days=days))
        return lead

    return make


def test_old_leads_are_erased_with_everything_about_them(old_lead):
    lead = old_lead(181, status=Lead.Status.COLLECTED)
    approve_lead(lead, by_human=True)  # an invitation and a send_invite job
    set_verdict(lead, Lead.Verdict.QUALIFIED, "ok")  # a qualification
    log_activity(lead.campaign.account, "Une ligne du journal.", lead=lead)

    assert purge_old_leads(NOW, 180) == 1

    assert not Lead.objects.exists()
    assert not Invitation.objects.exists()
    assert not Qualification.objects.exists()
    assert not Job.objects.filter(lead__isnull=False).exists()
    assert not ActivityLog.objects.filter(message="Une ligne du journal.").exists()


def test_recent_and_kept_leads_stay(old_lead):
    recent = old_lead(179)
    kept = old_lead(400, keep=True)
    old_lead(181)
    assert purge_old_leads(NOW, 180) == 1
    assert set(Lead.objects.values_list("pk", flat=True)) == {recent.pk, kept.pk}


def test_expiry_does_not_forbid_a_later_collection(old_lead):
    old_lead(300)
    purge_old_leads(NOW, 180)
    assert not Exclusion.objects.exists()


@pytest.fixture
def worker():
    return Worker(lambda account: None, clock=lambda: NOW, rng=random.Random(1))


def test_the_worker_purges_once_a_day(worker, old_lead):
    old_lead(200)
    assert not worker.tick()  # nothing to run, but the day's purge is done
    assert not Lead.objects.exists()

    later = old_lead(200)
    worker.tick()
    assert Lead.objects.filter(pk=later.pk).exists()  # same day: not purged again

    worker.purged_on -= timedelta(days=1)  # the next day
    worker.tick()
    assert not Lead.objects.exists()


def test_the_retention_period_is_configurable(worker, old_lead, settings):
    settings.LEAD_RETENTION_DAYS = 30
    old_lead(31)
    recent = old_lead(29)
    worker.tick()
    assert list(Lead.objects.values_list("pk", flat=True)) == [recent.pk]
