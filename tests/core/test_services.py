from datetime import timedelta

import pytest
from django.utils import timezone

from openprospect.core import models, services
from openprospect.core.contracts import BlockReason

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("flow", ["invite_first", "qualify_first"])
@pytest.mark.parametrize("status", models.Lead.Status.values)
def test_human_approval_table(make_campaign, make_lead, flow, status):
    common = {"skipped", "invite_failed", "invite_queued"}
    allowed = {
        "invite_first": {"collected"} | common,
        "qualify_first": {"extracted", "evaluated"} | common,
    }
    lead = make_lead(campaign=make_campaign(flow=flow), status=status)

    if status not in allowed[flow]:
        with pytest.raises(services.NotAllowed):
            services.approve_lead(lead, by_human=True)
        assert not models.Invitation.objects.exists()
        return

    assert services.approve_lead(lead, by_human=True).status == "queued"
    lead.refresh_from_db()
    assert lead.status == "invite_queued"
    assert lead.verdict == "none"
    assert not lead.qualifications.exists()
    assert lead.jobs.get().kind == "send_invite"


@pytest.mark.parametrize("verdict", models.Lead.Verdict.values)
@pytest.mark.parametrize("flow", ["invite_first", "qualify_first"])
@pytest.mark.parametrize("status", models.Lead.Status.values)
def test_automatic_approval_table(make_campaign, make_lead, flow, status, verdict):
    campaign = make_campaign(flow=flow, invite_mode="auto")
    lead = make_lead(campaign=campaign, status=status, verdict=verdict)
    allowed = (flow == "invite_first" and status == "collected") or (
        flow == "qualify_first" and status == "evaluated" and verdict == "qualified"
    )

    if allowed:
        assert services.approve_lead(lead, by_human=False).status == "queued"
    else:
        with pytest.raises(services.NotAllowed):
            services.approve_lead(lead, by_human=False)
        assert not models.Invitation.objects.exists()


def test_manual_mode_never_approves_automatically(make_lead):
    with pytest.raises(services.NotAllowed):
        services.approve_lead(make_lead(), by_human=False)


def test_double_click_creates_one_job(make_lead):
    lead = make_lead()

    services.approve_lead(lead, by_human=True)
    services.approve_lead(lead, by_human=True)

    assert models.Job.objects.filter(kind="send_invite", lead=lead).count() == 1


def test_approve_refuses_excluded_person(make_lead):
    services.delete_lead(make_lead(public_id="jane"))
    again = make_lead(public_id="Jane")

    with pytest.raises(services.NotAllowed):
        services.approve_lead(again, by_human=True)
    assert not models.Invitation.objects.exists()


@pytest.mark.parametrize("status", ["queued", "sent", "unconfirmed", "accepted"])
def test_approve_refuses_person_invited_in_another_campaign(make_lead, status):
    first = make_lead(public_id="sam")
    models.Invitation.objects.create(lead=first, account=first.campaign.account, status=status)
    second = make_lead(public_id="sam")

    with pytest.raises(services.NotAllowed):
        services.approve_lead(second, by_human=True)


@pytest.mark.parametrize("status", ["sent", "unconfirmed", "accepted"])
def test_approve_never_touches_a_sent_invitation(make_lead, status):
    lead = make_lead(status="skipped")
    models.Invitation.objects.create(lead=lead, account=lead.campaign.account, status=status)

    with pytest.raises(services.NotAllowed):
        services.approve_lead(lead, by_human=True)
    assert models.Invitation.objects.get().status == status


@pytest.mark.parametrize("status", ["dry_run", "failed"])
def test_approve_requeues_an_invitation_that_never_left(make_lead, status):
    lead = make_lead(status="invite_failed")
    models.Invitation.objects.create(lead=lead, account=lead.campaign.account, status=status)

    assert not services.already_invited(lead.public_id)
    assert services.approve_lead(lead, by_human=True).status == "queued"


def test_batch_approval_reports_the_excluded_person(make_campaign, make_lead):
    services.delete_lead(make_lead(public_id="out"))
    campaign = make_campaign()
    leads = [make_lead(campaign=campaign, public_id=p) for p in ("one", "out", "two")]

    invitations = services.approve_leads(leads)

    assert [i.lead.public_id for i in invitations] == ["one", "two"]
    warning = models.ActivityLog.objects.get()
    assert (warning.level, warning.lead.public_id) == ("warn", "out")


def test_reject_skips_the_lead_and_keeps_the_verdict(make_lead):
    lead = make_lead()
    services.set_verdict(lead, "qualified", "bon profil")
    services.approve_lead(lead, by_human=True)

    services.reject_lead(lead, "Hors cible")

    lead.refresh_from_db()
    assert (lead.status, lead.verdict) == ("skipped", "qualified")
    assert not models.Invitation.objects.exists()
    assert lead.jobs.get().status == "cancelled"


def test_reject_refuses_sent_invitation(make_lead):
    lead = make_lead(status="invited")
    models.Invitation.objects.create(lead=lead, account=lead.campaign.account, status="sent")

    with pytest.raises(services.NotAllowed):
        services.reject_lead(lead, "trop tard")


def test_set_verdict_records_a_human_opinion_only(make_lead):
    lead = make_lead(status="accepted")

    services.set_verdict(lead, "rejected", "Pas la cible")

    lead.refresh_from_db()
    assert (lead.status, lead.verdict) == ("accepted", "rejected")
    assert lead.qualifications.get().mode == "human"
    with pytest.raises(services.NotAllowed):
        services.set_verdict(lead, "none", "")


def test_pause_searches_does_not_block_the_account(make_account):
    account = make_account()
    until = timezone.now() + timedelta(days=10)

    services.pause_searches(account, until)
    services.pause_searches(account, until)

    account.refresh_from_db()
    assert account.search_paused_until == until
    assert (account.status, account.reduced_until) == ("connected", None)
    assert account.activity.get().level == "alert"


def test_search_warning_alerts_once_per_month(make_account):
    account = make_account()

    services.mark_search_warning(account)
    services.mark_search_warning(account)
    assert account.activity.count() == 1

    account.search_warning_at = timezone.now() - timedelta(days=40)
    account.save()
    services.mark_search_warning(account)
    assert account.activity.count() == 2


def test_delete_lead_erases_everything_and_excludes(make_lead):
    lead = make_lead(public_id="alex-durand", full_name="Alex Durand")
    other = make_lead(public_id="alex-durand", full_name="Alex Durand")
    services.approve_lead(lead, by_human=True)
    services.log_activity(lead.campaign.account, "Alex Durand vu", lead=lead)
    services.log_activity(other.campaign.account, "Alex Durand revu", lead=other)

    services.delete_lead(lead)

    for model in (
        models.Lead,
        models.Invitation,
        models.Job,
        models.Qualification,
        models.ActivityLog,
    ):
        assert not model.objects.exists(), model.__name__
    exclusion = models.Exclusion.objects.get()
    assert services.is_excluded("alex-durand")
    stored = f"{exclusion.public_id_hash} {exclusion.reason}".lower()
    assert "alex" not in stored and "durand" not in stored


def test_enqueue_does_not_duplicate(make_account):
    account = make_account()

    first = services.enqueue(account, "search_page", payload={"source_id": 1})
    assert services.enqueue(account, "search_page", payload={"source_id": 1}) == first
    assert services.enqueue(account, "search_page", payload={"source_id": 2}) != first

    first.status = "running"
    first.save()
    assert services.enqueue(account, "search_page", payload={"source_id": 1}) == first

    first.status = "done"
    first.save()
    assert services.enqueue(account, "search_page", payload={"source_id": 1}) != first


def test_start_campaign_queues_first_source_by_position(make_campaign):
    campaign = make_campaign()
    for position, status in ((0, "done"), (2, "pending"), (1, "pending")):
        models.Source.objects.create(
            campaign=campaign,
            label=str(position),
            search_url="https://www.linkedin.com/search/results/people/",
            position=position,
            status=status,
        )

    services.start_campaign(campaign)

    expected = campaign.sources.get(position=1)
    assert models.Job.objects.get().payload == {"source_id": expected.pk}


def test_block_sets_reduced_until_and_resume_keeps_it(make_account):
    account = make_account(connected_at=timezone.now())

    services.block_account(account, BlockReason.CAPTCHA, "page de vérification")
    services.pause_account(account)

    assert account.status == "blocked"
    delta = account.reduced_until - timezone.now()
    assert timedelta(days=6, hours=23) < delta <= timedelta(days=7)
    assert account.activity.get().level == "alert"
    reduced_until = account.reduced_until

    services.resume_account(account)
    account.refresh_from_db()
    assert account.status == "connected"
    assert account.blocked_at is None
    assert account.reduced_until == reduced_until
