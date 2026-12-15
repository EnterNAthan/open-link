"""The `qualify` job: verdict on a lead whose profile has been read."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from openprospect.core import services
from openprospect.core.contracts import Browser, Criterion, NewJob, ProfileData, ScenarioSpec
from openprospect.core.models import Campaign, CompanyCheck, Job, Lead, Qualification
from openprospect.llm.api import LLMError
from openprospect.qualify.api import AI_FAILURE, titles_key
from openprospect.qualify.assess import CheckNeeded, assess
from openprospect.qualify.rules import Assessment

CHECK_VALIDITY = timedelta(days=90)


def _decided_by_human(lead: Lead) -> bool:
    return lead.qualifications.filter(mode=Qualification.Mode.HUMAN).exists()


def _advance(lead: Lead) -> None:
    """qualify_first only. Invited and accepted leads keep their status."""
    if (
        lead.campaign.flow == Campaign.Flow.QUALIFY_FIRST
        and lead.status == Lead.Status.EXTRACTED
    ):
        lead.status = Lead.Status.EVALUATED


def qualify(job: Job, browser: Browser | None) -> list[NewJob]:
    lead = (
        Lead.objects.select_related("campaign__account", "campaign__scenario")
        .filter(pk=job.lead_id)
        .first()
    )
    # A skipped lead was refused: it must not cost a company visit.
    if lead is None or lead.status == Lead.Status.SKIPPED:
        return []
    if _decided_by_human(lead):
        _advance(lead)
        lead.save(update_fields=["status"])
        return []

    account = lead.campaign.account
    version = lead.campaign.scenario.versions.order_by("-number").first()
    if version is None or not lead.profile:
        services.log_activity(
            account, "Qualification impossible : profil ou scénario absent.", "warn", lead
        )
        return []
    profile = ProfileData.from_dict(lead.profile)
    company_url = lead.company_url or profile.current_position.company_url

    def find_check(criterion: Criterion) -> CompanyCheck | None:
        return CompanyCheck.objects.filter(
            company_url=company_url,
            titles_key=titles_key(criterion),
            checked_at__gte=timezone.now() - CHECK_VALIDITY,
        ).first()

    try:
        result = assess(
            ScenarioSpec.from_dict(version.spec),
            profile,
            mode=lead.campaign.validation_mode,
            threshold=version.threshold,
            company_url=company_url,
            find_check=find_check,
        )
    except LLMError as error:
        # Not raised: the worker would count it as a LinkedIn error and block the account.
        services.log_activity(account, f"{AI_FAILURE} {error}", "alert", lead)
        return []
    if isinstance(result, CheckNeeded):
        payload = {"criterion_id": result.criterion_id}
        return [NewJob("check_company", lead_id=lead.pk, payload=payload)]
    _save(lead.pk, version, result)
    return []


@transaction.atomic
def _save(lead_id: int, version, result: Assessment) -> None:
    # Read again: a human may have acted while the model was answering.
    lead = Lead.objects.select_related("campaign__account").filter(pk=lead_id).first()
    if lead is None or lead.status == Lead.Status.SKIPPED or _decided_by_human(lead):
        return
    Qualification.objects.create(
        lead=lead,
        scenario_version=version,
        mode=lead.campaign.validation_mode,
        score=result.score,
        verdict=result.verdict,
        reason=result.reason,
        signals=result.signals,
        model=result.model,
    )
    lead.verdict = result.verdict
    _advance(lead)
    lead.save(update_fields=["verdict", "status"])

    if (
        lead.campaign.flow == Campaign.Flow.QUALIFY_FIRST
        and lead.campaign.invite_mode == Campaign.InviteMode.AUTO
        and lead.status == Lead.Status.EVALUATED
        and lead.verdict == Lead.Verdict.QUALIFIED
    ):
        try:
            services.approve_lead(lead, by_human=False)
        except services.NotAllowed as error:
            services.log_activity(
                lead.campaign.account, f"Invitation non créée : {error}", "warn", lead
            )
