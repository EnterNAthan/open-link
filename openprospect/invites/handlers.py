"""Invitation jobs: send a connection request once, then notice who accepted.

`limits` decides when an action may run (lesson L-003). The rules here are about one
invitation: when to click, when to stop, and what must never be tried twice.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from openprospect.core import services
from openprospect.core.contracts import (
    BlockedError,
    BlockReason,
    Browser,
    NewJob,
    ProfileData,
    ScenarioSpec,
    SearchLimitReached,
    SkipLead,
)
from openprospect.core.models import ActivityLog, Campaign, Invitation, Job, Lead
from openprospect.invites import page as invite_page
from openprospect.invites.page import State
from openprospect.limits.api import record
from openprospect.linkedin import readcheck
from openprospect.linkedin import selectors as sel
from openprospect.linkedin.handlers import expect_profile_page, is_missing
from openprospect.linkedin.profile import parse_profile
from openprospect.qualify.api import precheck

logger = logging.getLogger(__name__)

MAX_ABSENT_TRIES = 3  # the button was missing on 3 different days: give up
ABSENT_RETRY = timedelta(days=1)


def _need_browser(browser: Browser | None) -> Browser:
    if browser is None:
        raise RuntimeError("Ce job demande un navigateur.")
    return browser


# --- send_invite ---


def _still_wanted(lead: Lead | None, invitation: Invitation | None) -> bool:
    """The queue may be stale: a human may have refused, excluded or paused meanwhile."""
    return (
        lead is not None
        and invitation is not None
        and invitation.status == Invitation.Status.QUEUED
        and lead.campaign.status == Campaign.Status.ACTIVE
        and not services.is_excluded(lead.public_id)
    )


def _fail_invitation(lead: Lead, invitation: Invitation, status: str, reason: str) -> None:
    invitation.status = Invitation.Status.FAILED
    invitation.error = reason[:500]
    invitation.save(update_fields=["status", "error"])
    lead.status = status
    lead.status_reason = reason[:500]
    lead.save(update_fields=["status", "status_reason"])
    services.log_activity(lead.campaign.account, f"Invitation non envoyée : {reason}", lead=lead)


def _mark_sent(lead: Lead, invitation: Invitation, confirmed: bool = True) -> None:
    """`confirmed=False`: the click happened but the page never showed "Pending"."""
    invitation.status = Invitation.Status.SENT if confirmed else Invitation.Status.UNCONFIRMED
    invitation.sent_at = timezone.now()
    invitation.error = "" if confirmed else "Envoi non confirmé par LinkedIn."
    invitation.save(update_fields=["status", "sent_at", "error"])
    lead.status = Lead.Status.INVITED
    lead.status_reason = "" if confirmed else "Envoi à vérifier à la main dans LinkedIn."
    lead.save(update_fields=["status", "status_reason"])
    account = lead.campaign.account
    if confirmed:
        services.log_activity(account, "Invitation envoyée.", lead=lead)
    else:
        message = "Invitation cliquée mais non confirmée : à vérifier à la main dans LinkedIn."
        services.log_activity(account, message, level=ActivityLog.Level.ALERT, lead=lead)


def _check_identity(url: str, lead: Lead) -> None:
    found = invite_page.public_id_from_url(url)
    if not found:
        raise RuntimeError(f"Page inattendue : {url.split('?')[0]}")
    if found != lead.public_id.strip().lower():
        raise SkipLead("Le profil ouvert n'est pas celui du lead.")


def _save_profile(lead: Lead, browser: Browser) -> ProfileData:
    """Read the profile on the open page and keep it on the lead (no click, no rule)."""
    profile = parse_profile(browser.page)
    account = lead.campaign.account
    readcheck.seen(account, "profile_experience", bool(profile.experiences))
    readcheck.seen(account, "profile_headline", bool(profile.headline))
    lead.profile = profile.to_dict()
    lead.save(update_fields=["profile"])
    return profile


def _precheck_profile(lead: Lead, browser: Browser) -> bool:
    """Read the profile on the page and apply the free rules. True: do not invite."""
    profile = _save_profile(lead, browser)
    version = lead.campaign.scenario.versions.order_by("-number").first()
    result = precheck(profile, ScenarioSpec.from_dict(version.spec)) if version else None
    refused = result is not None and (
        result.result == "not_met"
        # A human validated an unknown: keep going. Automatically approved: not on a doubt.
        or (result.result == "unknown" and lead.campaign.invite_mode == Campaign.InviteMode.AUTO)
    )
    if refused:
        with transaction.atomic():
            invitation = Invitation.objects.get(lead=lead)
            reason = result.reason or "Profil hors cible."
            _fail_invitation(lead, invitation, Lead.Status.SKIPPED, reason)
    return refused


def _give_up_for_today(job: Job, lead: Lead, invitation: Invitation) -> None:
    tries = int(job.payload.get("absent", 0)) + 1
    if tries >= MAX_ABSENT_TRIES:
        _fail_invitation(
            lead,
            invitation,
            Lead.Status.INVITE_FAILED,
            f"Bouton « Se connecter » absent {tries} jours de suite.",
        )
        return
    services.enqueue(
        lead.campaign.account,
        "send_invite",
        lead=lead,
        payload={"absent": tries},
        run_after=timezone.now() + ABSENT_RETRY,
    )
    services.log_activity(
        lead.campaign.account,
        f"Bouton « Se connecter » absent ({tries}/{MAX_ABSENT_TRIES}) : nouvel essai demain.",
        level=ActivityLog.Level.WARN,
        lead=lead,
    )


def _dry_run(lead: Lead, invitation: Invitation) -> None:
    """Everything but the click. The lead can be approved again for a real send."""
    invitation.status = Invitation.Status.DRY_RUN
    invitation.error = ""
    invitation.save(update_fields=["status", "error"])
    qualify_first = lead.campaign.flow == Campaign.Flow.QUALIFY_FIRST
    lead.status = Lead.Status.EVALUATED if qualify_first else Lead.Status.COLLECTED
    lead.status_reason = ""
    lead.save(update_fields=["status", "status_reason"])
    services.log_activity(
        lead.campaign.account, "Invitation simulée (DRY_RUN) : aucun clic d'envoi.", lead=lead
    )


def _raise_if_limit(page) -> None:
    if invite_page.invite_limit_reached(page):
        raise BlockedError(BlockReason.INVITE_LIMIT, "Limite d'invitations atteinte.")


def _click_and_confirm(browser: Browser, lead: Lead, state: State) -> bool:
    """Click, send, then look for "Pending". True if confirmed."""
    browser.click(invite_page.connect_button(browser.page, state))
    invite_page.finish_invitation(browser)
    _raise_if_limit(browser.page)
    if invite_page.is_pending(browser.page):
        return True
    browser.open(lead.profile_url)  # reload once, never click again
    browser.read()
    _raise_if_limit(browser.page)
    return invite_page.is_pending(browser.page)


def send_invite(job: Job, browser: Browser | None) -> list[NewJob]:
    lead = (
        Lead.objects.select_related("campaign__account", "campaign__scenario")
        .filter(pk=job.lead_id)
        .first()
    )
    invitation = Invitation.objects.filter(lead=lead).first() if lead else None
    if not _still_wanted(lead, invitation):
        return []
    browser = _need_browser(browser)

    browser.open(lead.profile_url)
    expect_profile_page(browser.page)
    browser.read()
    _check_identity(browser.page.url, lead)

    try:
        state = invite_page.read_state(browser)
    except invite_page.HeaderNotFound:
        if is_missing(browser.page):
            raise SkipLead("Profil introuvable.") from None
        raise
    if state is State.PENDING:  # resumed after a crash: the invitation is already out
        if not lead.profile:  # invited by hand or by another tool: qualify needs it later
            _save_profile(lead, browser)
        _mark_sent(lead, invitation)
        return []
    if state is State.CONNECTED:
        raise SkipLead("Déjà en relation.")
    if state is State.ABSENT:
        _give_up_for_today(job, lead, invitation)
        return []

    if not lead.profile and _precheck_profile(lead, browser):
        return []

    expected = lead.full_name or (lead.profile or {}).get("full_name", "")
    label = invite_page.label_name(invite_page.connect_button(browser.page, state))
    if label and not invite_page.same_name(label, expected):
        raise SkipLead("Le bouton « Se connecter » vise une autre personne que le lead.")

    # Nothing may cover the profile: it could be a warning we do not know. The "More" menu
    # is not a dialog.
    if any(item.is_visible() for item in browser.page.locator(sel.INVITE_DIALOG).all()):
        raise BlockedError(
            BlockReason.PAGE_CHANGED,
            "Une fenêtre inattendue est affichée sur le profil : aucune invitation cliquée. "
            "Regardez le navigateur.",
        )

    if settings.DRY_RUN:
        _dry_run(lead, invitation)
        return []

    record(lead.campaign.account, "invite", timezone.now())
    try:
        confirmed = _click_and_confirm(browser, lead, state)
    except (BlockedError, SkipLead):
        raise
    except SearchLimitReached:
        # Unexpected here: the worker blocks the account. Never click again.
        _mark_sent(lead, invitation, confirmed=False)
        raise
    except Exception:
        # The click may have gone through: trying again could invite twice.
        logger.exception("Envoi non confirmé pour le lead %s", lead.pk)
        _mark_sent(lead, invitation, confirmed=False)
        return []
    _mark_sent(lead, invitation, confirmed=confirmed)
    return []


# --- check_acceptances ---


def check_acceptances(job: Job, browser: Browser | None) -> list[NewJob]:
    browser = _need_browser(browser)
    browser.open(sel.CONNECTIONS_URL)
    readcheck.check_landing(browser.page, "connections")
    browser.read()
    page = browser.page
    links = page.locator(sel.CONNECTIONS_LIST).locator(sel.CONNECTIONS_PROFILE_LINK)
    seen = {
        invite_page.public_id_from_url(href)
        for href in links.evaluate_all("els => els.map(e => e.getAttribute('href') || '')")
    }
    seen.discard("")
    readcheck.seen(job.account, "connections", bool(seen))
    if not seen:  # never read as "nobody accepted"
        raise RuntimeError("Page des relations illisible : aucun lien de profil.")

    waiting = Invitation.objects.filter(
        account=job.account,
        status__in=(Invitation.Status.SENT, Invitation.Status.UNCONFIRMED),
    ).select_related("lead")
    new_jobs = []
    for invitation in waiting:
        lead = invitation.lead
        if lead.public_id.strip().lower() not in seen:
            continue
        with transaction.atomic():
            invitation.status = Invitation.Status.ACCEPTED
            invitation.accepted_at = timezone.now()
            invitation.save(update_fields=["status", "accepted_at"])
            lead.status = Lead.Status.ACCEPTED
            lead.status_reason = ""
            lead.save(update_fields=["status", "status_reason"])
        services.log_activity(job.account, "Invitation acceptée.", lead=lead)
        if lead.verdict == Lead.Verdict.NONE:
            new_jobs.append(NewJob("qualify", lead_id=lead.pk))
    return new_jobs
