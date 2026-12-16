"""Shared services: the only code outside the worker that creates jobs."""

import hashlib
import hmac
from collections.abc import Iterable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from openprospect.core.contracts import BlockReason
from openprospect.core.log_filter import mask
from openprospect.core.models import (
    Account,
    ActivityLog,
    Campaign,
    Exclusion,
    Invitation,
    Job,
    Lead,
    Qualification,
    Source,
)

REDUCED_LIMITS_DAYS = 7
# LinkedIn resets the monthly search limit at midnight, Pacific time.
_LINKEDIN_TZ = ZoneInfo("America/Los_Angeles")

# A queued invitation counts: it must block a second one for the same person.
_ENGAGED = (
    Invitation.Status.QUEUED,
    Invitation.Status.SENT,
    Invitation.Status.UNCONFIRMED,
    Invitation.Status.ACCEPTED,
)
_SENT = (Invitation.Status.SENT, Invitation.Status.UNCONFIRMED, Invitation.Status.ACCEPTED)

# Lead statuses approve_lead accepts, per flow (table in docs/DATA-MODEL.md).
_HUMAN_COMMON = (Lead.Status.SKIPPED, Lead.Status.INVITE_FAILED, Lead.Status.INVITE_QUEUED)
_APPROVABLE_BY_HUMAN = {
    Campaign.Flow.INVITE_FIRST: (Lead.Status.COLLECTED, *_HUMAN_COMMON),
    Campaign.Flow.QUALIFY_FIRST: (Lead.Status.EXTRACTED, Lead.Status.EVALUATED, *_HUMAN_COMMON),
}


class NotAllowed(ValueError):
    """The action is refused. The message is shown to the user."""


def _hash_public_id(public_id: str) -> str:
    normalized = public_id.strip().lower().encode()
    return hmac.new(settings.SECRET_KEY.encode(), normalized, hashlib.sha256).hexdigest()


def is_excluded(public_id: str) -> bool:
    return Exclusion.objects.filter(public_id_hash=_hash_public_id(public_id)).exists()


def already_invited(public_id: str) -> bool:
    """True if this person has a queued or sent invitation, in any campaign."""
    return Invitation.objects.filter(
        lead__public_id__iexact=public_id.strip(), status__in=_ENGAGED
    ).exists()


def log_activity(
    account: Account, message: str, level: str = "info", lead: Lead | None = None
) -> None:
    """Pass lead for anything about a person, so that deleting the lead erases it."""
    ActivityLog.objects.create(account=account, lead=lead, level=level, message=mask(message))


@transaction.atomic
def enqueue(
    account: Account,
    kind: str,
    lead: Lead | None = None,
    payload: dict | None = None,
    run_after=None,
) -> Job:
    """Create a job, or return the identical pending or running one."""
    payload = payload or {}
    open_jobs = Job.objects.filter(
        account=account,
        kind=kind,
        lead=lead,
        status__in=(Job.Status.PENDING, Job.Status.RUNNING),
    )
    for job in open_jobs:
        if job.payload == payload:
            return job
    return Job.objects.create(
        account=account,
        kind=kind,
        lead=lead,
        payload=payload,
        run_after=run_after or timezone.now(),
    )


@transaction.atomic
def start_campaign(campaign: Campaign) -> None:
    """Queue the first page of the first source still to be collected."""
    if campaign.status == Campaign.Status.ARCHIVED:
        raise NotAllowed("Cette campagne est archivée.")
    source = (
        campaign.sources.filter(status__in=(Source.Status.PENDING, Source.Status.RUNNING))
        .order_by("position", "id")
        .first()
    )
    if source is None:
        raise NotAllowed("Aucune recherche à lancer dans cette campagne.")
    campaign.status = Campaign.Status.ACTIVE
    campaign.save(update_fields=["status"])
    enqueue(campaign.account, "search_page", payload={"source_id": source.pk})


def _may_auto_approve(lead: Lead) -> bool:
    if lead.campaign.invite_mode != Campaign.InviteMode.AUTO:
        return False
    if lead.campaign.flow == Campaign.Flow.INVITE_FIRST:
        return lead.status == Lead.Status.COLLECTED
    return lead.status == Lead.Status.EVALUATED and lead.verdict == Lead.Verdict.QUALIFIED


@transaction.atomic
def approve_lead(lead: Lead, by_human: bool) -> Invitation:
    """Queue an invitation. Writes no verdict. Raises NotAllowed."""
    lead = Lead.objects.select_related("campaign__account").get(pk=lead.pk)
    if is_excluded(lead.public_id):
        raise NotAllowed("Cette personne est dans la liste d'exclusion.")
    others = Invitation.objects.filter(
        lead__public_id__iexact=lead.public_id, status__in=_ENGAGED
    ).exclude(lead=lead)
    if others.exists():
        raise NotAllowed("Cette personne est déjà invitée dans une autre campagne.")
    if by_human:
        if lead.status not in _APPROVABLE_BY_HUMAN[lead.campaign.flow]:
            raise NotAllowed("Ce lead ne peut pas être validé dans son état actuel.")
    elif not _may_auto_approve(lead):
        raise NotAllowed("Validation automatique refusée pour ce lead.")

    account = lead.campaign.account
    invitation = Invitation.objects.filter(lead=lead).first()
    if invitation is None:
        invitation = Invitation.objects.create(lead=lead, account=account)
    elif invitation.status in _SENT:
        raise NotAllowed("Cette personne est déjà invitée.")
    elif invitation.status != Invitation.Status.QUEUED:
        invitation.status = Invitation.Status.QUEUED
        invitation.error = ""
        invitation.save(update_fields=["status", "error"])

    lead.status = Lead.Status.INVITE_QUEUED
    lead.status_reason = ""
    lead.save(update_fields=["status", "status_reason"])
    enqueue(account, "send_invite", lead=lead)
    return invitation


def approve_leads(leads: Iterable[Lead]) -> list[Invitation]:
    """Human batch approval. A refused lead is reported in the activity log, not fatal."""
    invitations = []
    for lead in leads:
        try:
            invitations.append(approve_lead(lead, by_human=True))
        except NotAllowed as error:
            log_activity(
                lead.campaign.account,
                f"Validation refusée : {error}",
                level=ActivityLog.Level.WARN,
                lead=lead,
            )
    return invitations


@transaction.atomic
def reject_lead(lead: Lead, reason: str) -> None:
    """Human refusal before sending. The verdict is left untouched."""
    lead = Lead.objects.get(pk=lead.pk)
    invitation = Invitation.objects.filter(lead=lead).first()
    if invitation and invitation.status in _SENT:
        raise NotAllowed("L'invitation est déjà partie : ce lead ne peut plus être écarté.")
    if lead.jobs.filter(kind="send_invite", status=Job.Status.RUNNING).exists():
        raise NotAllowed("L'invitation est en cours d'envoi.")
    if invitation and invitation.status == Invitation.Status.QUEUED:
        invitation.delete()
    lead.jobs.filter(status=Job.Status.PENDING).update(status=Job.Status.CANCELLED)
    lead.status = Lead.Status.SKIPPED
    lead.status_reason = reason[:500]
    lead.save(update_fields=["status", "status_reason"])


@transaction.atomic
def set_verdict(lead: Lead, verdict: str, reason: str) -> None:
    """Human opinion: recorded as a 'human' qualification, the status does not change."""
    scores = {Lead.Verdict.QUALIFIED: 100, Lead.Verdict.UNSURE: 50, Lead.Verdict.REJECTED: 0}
    if verdict not in scores:
        raise NotAllowed("Verdict inconnu.")
    lead.verdict = verdict
    lead.save(update_fields=["verdict"])
    version = lead.campaign.scenario.versions.order_by("-number").first()
    if version is not None:
        Qualification.objects.create(
            lead=lead,
            scenario_version=version,
            mode=Qualification.Mode.HUMAN,
            score=scores[verdict],
            verdict=verdict,
            reason=reason,
        )


@transaction.atomic
def delete_lead(lead: Lead) -> None:
    """Erase the person from every campaign and never collect them again."""
    Exclusion.objects.get_or_create(
        public_id_hash=_hash_public_id(lead.public_id), defaults={"reason": "deleted"}
    )
    Lead.objects.filter(public_id__iexact=lead.public_id).delete()


@transaction.atomic
def purge_old_leads(now: datetime, days: int) -> int:
    """Retention: erase the leads collected more than `days` days ago, except the kept ones.

    Same cascade as delete_lead, but no Exclusion: expiry is not a request to be forgotten,
    the person may be found again by a later search.
    """
    expired = Lead.objects.filter(collected_at__lt=now - timedelta(days=days), keep=False)
    count = expired.count()
    expired.delete()
    return count


def pause_account(account: Account) -> None:
    # A blocked account stays blocked: pausing must not hide the alert.
    Account.objects.filter(pk=account.pk).exclude(status=Account.Status.BLOCKED).update(
        status=Account.Status.PAUSED
    )
    account.refresh_from_db()


@transaction.atomic
def block_account(account: Account, reason: BlockReason, detail: str) -> None:
    now = timezone.now()
    account.status = Account.Status.BLOCKED
    account.block_reason = reason
    account.blocked_at = now
    account.reduced_until = now + timedelta(days=REDUCED_LIMITS_DAYS)
    account.save(update_fields=["status", "block_reason", "blocked_at", "reduced_until"])
    message = f"Compte bloqué : {reason}. {detail}".strip()
    log_activity(account, message, level=ActivityLog.Level.ALERT)


def resume_account(account: Account) -> None:
    """Human action only. reduced_until is kept on purpose."""
    account.refresh_from_db()
    if account.status not in (Account.Status.PAUSED, Account.Status.BLOCKED):
        return
    account.status = (
        Account.Status.CONNECTED if account.connected_at else Account.Status.DISCONNECTED
    )
    account.block_reason = ""
    account.blocked_at = None
    account.save(update_fields=["status", "block_reason", "blocked_at"])


@transaction.atomic
def pause_searches(account: Account, until: datetime) -> None:
    """Monthly limit: stops searches only. Status and reduced_until are left untouched."""
    account.refresh_from_db()
    if account.search_paused_until == until:
        return
    account.search_paused_until = until
    account.save(update_fields=["search_paused_until"])
    local = timezone.localtime(until)
    message = (
        f"Limite mensuelle de recherche atteinte : recherches en pause jusqu'au "
        f"{local:%d/%m/%Y à %H:%M}. Les invitations continuent."
    )
    log_activity(account, message, level=ActivityLog.Level.ALERT)


@transaction.atomic
def mark_search_warning(account: Account) -> None:
    """Record LinkedIn's warning, with one alert per month."""
    account.refresh_from_db()
    now = timezone.now()
    previous = account.search_warning_at
    month = now.astimezone(_LINKEDIN_TZ).strftime("%Y-%m")
    if previous and previous.astimezone(_LINKEDIN_TZ).strftime("%Y-%m") == month:
        return
    account.search_warning_at = now
    account.save(update_fields=["search_warning_at"])
    log_activity(
        account,
        "LinkedIn signale que la limite mensuelle de recherche approche : rythme réduit.",
        level=ActivityLog.Level.ALERT,
    )
