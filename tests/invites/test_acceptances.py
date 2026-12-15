"""check_acceptances on the capture of the recent connections."""

import pytest

from openprospect.core.contracts import NewJob
from openprospect.core.models import Invitation, Lead
from openprospect.invites.handlers import check_acceptances
from openprospect.linkedin import selectors as sel


@pytest.fixture
def invited(make_campaign, make_lead):
    campaign = make_campaign()

    def make(public_id, status=Invitation.Status.SENT, verdict=Lead.Verdict.NONE):
        lead = make_lead(
            campaign, public_id=public_id, verdict=verdict, status=Lead.Status.INVITED
        )
        Invitation.objects.create(lead=lead, account=campaign.account, status=status)
        return lead

    make.account = campaign.account
    return make


@pytest.fixture
def run(fake_browser, invited, make_account):
    from openprospect.core.models import Job

    fake_browser.pages[sel.CONNECTIONS_URL] = "connections"

    def go():
        job = Job.objects.create(account=invited.account, kind="check_acceptances")
        return check_acceptances(job, fake_browser)

    return go


def status(lead):
    lead.refresh_from_db()
    return lead.status, lead.invitation.status


def test_un_seul_qualify_par_acceptation(run, invited):
    accepted = invited("personne-4")
    still_waiting = invited("personne-99")
    assert run() == [NewJob("qualify", lead_id=accepted.pk)]
    assert status(accepted) == (Lead.Status.ACCEPTED, Invitation.Status.ACCEPTED)
    assert accepted.invitation.accepted_at is not None
    assert status(still_waiting) == (Lead.Status.INVITED, Invitation.Status.SENT)
    # The same page read again the next day: nothing new.
    assert run() == []


def test_pas_de_qualify_si_le_verdict_existe(run, invited):
    lead = invited("personne-5", verdict=Lead.Verdict.QUALIFIED)
    assert run() == []
    assert status(lead) == (Lead.Status.ACCEPTED, Invitation.Status.ACCEPTED)


def test_une_invitation_non_confirmee_peut_etre_acceptee(run, invited):
    lead = invited("personne-6", status=Invitation.Status.UNCONFIRMED)
    assert run() == [NewJob("qualify", lead_id=lead.pk)]
    assert status(lead)[1] == Invitation.Status.ACCEPTED


def test_seules_les_invitations_envoyees_comptent(run, invited):
    queued = invited("personne-7", status=Invitation.Status.QUEUED)
    dry = invited("personne-8", status=Invitation.Status.DRY_RUN)
    assert run() == []
    assert queued.invitation.status == Invitation.Status.QUEUED
    assert dry.invitation.status == Invitation.Status.DRY_RUN


def test_la_casse_de_l_identifiant_est_ignoree(run, invited):
    lead = invited("PERSONNE-4")
    assert run() == [NewJob("qualify", lead_id=lead.pk)]
