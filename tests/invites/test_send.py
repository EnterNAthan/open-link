"""send_invite on synthetic pages (FR and EN) that count every click they receive."""

import pytest

from openprospect.core.contracts import (
    BlockedError,
    BlockReason,
    Position,
    ProfileData,
    SearchLimitReached,
    SkipLead,
)
from openprospect.core.models import ActionLog, Campaign, Exclusion, Invitation, Job, Lead
from openprospect.core.services import _hash_public_id, approve_lead
from openprospect.invites import handlers, page
from openprospect.invites.handlers import send_invite
from tests.invites.conftest import NAME
from tests.invites.pages import clicks


def state(lead):
    lead.refresh_from_db()
    return lead.status, lead.invitation.status


def invites_logged() -> int:
    return ActionLog.objects.filter(action="invite").count()


# --- the ways to find "Connect" ---


def test_bouton_direct_sans_note(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "direct")
    assert send_invite(job, browser) == []
    assert clicks(browser.page) == ["connect", "send"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)
    assert lead.invitation.sent_at is not None
    assert invites_logged() == 1


def test_bouton_direct_sans_fenetre(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "direct", modal="none")
    send_invite(job, browser)
    assert clicks(browser.page) == ["connect"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)


def test_bouton_dans_le_menu_plus(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "menu")
    send_invite(job, browser)
    assert clicks(browser.page) == ["more", "connect", "send"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)


def test_seul_le_bouton_de_l_en_tete_est_clique(real_send, invite, show, lang):
    # The page holds a copy of "Connect" in the profile card and suggestions with their own.
    lead, job = invite()
    browser = show(lang, "direct")
    send_invite(job, browser)
    assert "decoy" not in clicks(browser.page)
    assert "navmore" not in clicks(browser.page)


def test_deja_invite_ne_clique_rien(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "pending")
    send_invite(job, browser)
    assert clicks(browser.page) == []
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)
    assert invites_logged() == 0


def test_deja_invite_sans_profil_enregistre_le_profil_sans_controle(
    real_send, invite, show, parsed, lang
):
    parsed.profile = ProfileData(
        full_name=NAME, headline="Plombier", current_position=Position(title="Plombier")
    )
    lead, job = invite(read=False)
    browser = show(lang, "pending")
    send_invite(job, browser)
    assert parsed.calls == 1
    assert clicks(browser.page) == []
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)  # no precheck refusal
    lead.refresh_from_db()
    assert lead.profile["headline"] == "Plombier"


def test_deja_en_relation_ecarte_sans_clic(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "connected")
    with pytest.raises(SkipLead):
        send_invite(job, browser)
    assert "connect" not in clicks(browser.page)
    assert invites_logged() == 0


# --- checks before clicking ---


@pytest.mark.parametrize("kind", ["direct", "menu"])
@pytest.mark.parametrize("flow", [Campaign.Flow.INVITE_FIRST, Campaign.Flow.QUALIFY_FIRST])
def test_dry_run_n_envoie_rien(invite, show, lang, kind, flow):
    lead, job = invite(flow=flow)
    browser = show(lang, kind)
    send_invite(job, browser)
    log = clicks(browser.page)
    assert "connect" not in log and "send" not in log
    assert state(lead)[1] == Invitation.Status.DRY_RUN
    assert invites_logged() == 0
    back = Lead.Status.EVALUATED if flow == Campaign.Flow.QUALIFY_FIRST else Lead.Status.COLLECTED
    assert lead.status == back


def test_dry_run_puis_validation_reelle(invite, show, settings):
    lead, job = invite()
    send_invite(job, show("en", "direct"))
    approve_lead(lead, by_human=True)  # the lead is back in a state a human can approve
    settings.DRY_RUN = False
    browser = show("en", "direct")
    send_invite(job, browser)
    assert clicks(browser.page) == ["connect", "send"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)


def test_rien_a_faire_si_l_invitation_n_est_plus_en_attente(real_send, invite, fake_browser):
    lead, job = invite()
    Invitation.objects.filter(lead=lead).update(status=Invitation.Status.FAILED)
    assert send_invite(job, fake_browser) == []
    assert fake_browser.opened == []


def test_rien_a_faire_si_la_personne_est_exclue(real_send, invite, fake_browser):
    lead, job = invite()
    Exclusion.objects.create(public_id_hash=_hash_public_id(lead.public_id))
    assert send_invite(job, fake_browser) == []
    assert fake_browser.opened == []


def test_rien_a_faire_si_la_campagne_est_en_pause(real_send, invite, fake_browser):
    lead, job = invite()
    Campaign.objects.filter(pk=lead.campaign_id).update(status=Campaign.Status.PAUSED)
    assert send_invite(job, fake_browser) == []
    assert fake_browser.opened == []


def test_autre_profil_ouvert_est_ecarte(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "direct", redirect_to="quelquun-d-autre")
    with pytest.raises(SkipLead, match="pas celui du lead"):
        send_invite(job, browser)
    assert clicks(browser.page) == []


def test_bouton_qui_vise_une_autre_personne(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "direct", name="Marie Autre")
    with pytest.raises(SkipLead, match="autre personne"):
        send_invite(job, browser)
    assert "connect" not in clicks(browser.page)
    assert invites_logged() == 0


def test_titre_ou_suffixe_dans_le_nom_est_toleree(real_send, invite, show):
    lead, job = invite(full_name="Jean Test")
    browser = show("en", "direct", name="Jean Test, PhD")
    send_invite(job, browser)
    assert clicks(browser.page) == ["connect", "send"]


def test_bouton_absent_nouvel_essai_un_autre_jour(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "follow_only")
    assert send_invite(job, browser) == []
    retry = Job.objects.get(lead=lead, kind="send_invite", payload={"absent": 1})
    assert retry.run_after > job.run_after
    assert state(lead) == (Lead.Status.INVITE_QUEUED, Invitation.Status.QUEUED)
    assert invites_logged() == 0


def test_bouton_absent_trois_fois_invitation_echouee(real_send, invite, show, lang):
    lead, job = invite()
    job.payload = {"absent": 2}
    job.save()
    send_invite(job, show(lang, "follow_only"))
    assert state(lead) == (Lead.Status.INVITE_FAILED, Invitation.Status.FAILED)
    assert not Job.objects.filter(lead=lead, payload={"absent": 3}).exists()


# --- the precheck, when the profile was not read yet ---


def test_controle_negatif_ne_clique_rien(real_send, invite, show, parsed, lang):
    parsed.profile = ProfileData(
        full_name=NAME, headline="Plombier", current_position=Position(title="Plombier")
    )
    lead, job = invite(read=False)
    browser = show(lang, "direct")
    send_invite(job, browser)
    assert clicks(browser.page) == []
    assert invites_logged() == 0
    assert state(lead) == (Lead.Status.SKIPPED, Invitation.Status.FAILED)
    assert lead.profile["full_name"] == NAME  # the profile is kept
    assert lead.status_reason


def test_controle_inconnu_invite_en_manuel(real_send, invite, show, parsed, lang):
    parsed.profile = ProfileData(full_name=NAME)  # nothing to judge the title on
    lead, job = invite(read=False)
    browser = show(lang, "direct")
    send_invite(job, browser)
    assert clicks(browser.page) == ["connect", "send"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)
    assert parsed.calls == 1


def test_controle_inconnu_ecarte_en_automatique(real_send, invite, show, parsed, lang):
    parsed.profile = ProfileData(full_name=NAME)
    lead, job = invite(read=False, invite_mode=Campaign.InviteMode.AUTO)
    browser = show(lang, "direct")
    send_invite(job, browser)
    assert clicks(browser.page) == []
    assert state(lead) == (Lead.Status.SKIPPED, Invitation.Status.FAILED)


def test_controle_positif_invite(real_send, invite, show, parsed, lang):
    parsed.profile = ProfileData(
        full_name=NAME, headline="Developer", current_position=Position(title="Developer")
    )
    lead, job = invite(read=False)
    browser = show(lang, "direct")
    send_invite(job, browser)
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)
    assert lead.profile["headline"] == "Developer"


def test_profil_deja_lu_n_est_pas_recontrole(real_send, invite, show, parsed, lang):
    lead, job = invite(read=True)
    send_invite(job, show(lang, "direct"))
    assert parsed.calls == 0


def test_ecarte_puis_approuve_par_un_humain_sans_nouveau_controle(
    real_send, invite, show, parsed, lang
):
    parsed.profile = ProfileData(
        full_name=NAME, headline="Plombier", current_position=Position(title="Plombier")
    )
    lead, job = invite(read=False)
    send_invite(job, show(lang, "direct"))
    assert state(lead) == (Lead.Status.SKIPPED, Invitation.Status.FAILED)

    approve_lead(lead, by_human=True)
    browser = show(lang, "direct")
    send_invite(Job.objects.get(lead=lead, kind="send_invite"), browser)
    assert clicks(browser.page) == ["connect", "send"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)
    assert parsed.calls == 1


# --- after the click: never twice ---


def test_crash_apres_l_envoi_puis_reprise_une_seule_invitation(
    real_send, invite, show, monkeypatch, lang
):
    class Crash(BaseException):
        pass

    lead, job = invite()
    browser = show(lang, "direct")
    real_mark = handlers._mark_sent

    def crash(*args, **kwargs):
        raise Crash

    monkeypatch.setattr(handlers, "_mark_sent", crash)
    with pytest.raises(Crash):
        send_invite(job, browser)
    assert state(lead)[1] == Invitation.Status.QUEUED  # nothing was written

    monkeypatch.setattr(handlers, "_mark_sent", real_mark)
    send_invite(job, show(lang, "direct"))  # the worker runs the job again
    assert clicks(browser.page) == ["connect", "send"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)


def test_envoi_non_confirme_aucun_nouvel_essai(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "direct", confirms=False)
    send_invite(job, browser)
    assert clicks(browser.page) == ["connect", "send"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.UNCONFIRMED)
    alert = lead.activity.filter(level="alert")
    assert alert.exists()

    send_invite(job, browser)  # a second run does nothing
    assert clicks(browser.page) == ["connect", "send"]
    assert invites_logged() == 1


def test_erreur_apres_le_clic_ne_rejoue_pas_le_clic(real_send, invite, show, monkeypatch, lang):
    lead, job = invite()
    browser = show(lang, "direct")

    def boom(_browser):
        raise RuntimeError("la page a planté")

    monkeypatch.setattr(page, "finish_invitation", boom)
    assert send_invite(job, browser) == []
    assert clicks(browser.page) == ["connect"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.UNCONFIRMED)


def test_limite_de_recherche_apres_le_clic_remonte_sans_reclic(
    real_send, invite, show, monkeypatch, lang
):
    lead, job = invite()
    browser = show(lang, "direct")

    def boom(_browser):
        raise SearchLimitReached()

    monkeypatch.setattr(page, "finish_invitation", boom)
    with pytest.raises(SearchLimitReached):
        send_invite(job, browser)
    assert clicks(browser.page) == ["connect"]
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.UNCONFIRMED)


def test_limite_d_invitations_bloque(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "direct", modal="limit")
    with pytest.raises(BlockedError) as error:
        send_invite(job, browser)
    assert error.value.reason == BlockReason.INVITE_LIMIT
    assert "send" not in clicks(browser.page)
    assert state(lead)[1] == Invitation.Status.QUEUED  # sent again once a human resumes


def test_email_demande_ferme_et_ecarte(real_send, invite, show, lang):
    lead, job = invite()
    browser = show(lang, "direct", modal="email")
    with pytest.raises(SkipLead, match="email"):
        send_invite(job, browser)
    assert clicks(browser.page) == ["connect", "dismiss"]
