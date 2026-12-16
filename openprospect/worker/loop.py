"""Claims jobs one by one and runs their handlers. limits decides, the worker executes."""

import logging
import random
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from openprospect.core.contracts import (
    BlockedError,
    BlockReason,
    Browser,
    NewJob,
    SearchLimitReached,
    SkipLead,
)
from openprospect.core.log_filter import mask
from openprospect.core.models import (
    Account,
    ActivityLog,
    Campaign,
    Invitation,
    Job,
    Lead,
    Setting,
    Source,
)
from openprospect.core.registry import REGISTRY, get_handler
from openprospect.core.services import (
    NotAllowed,
    block_account,
    enqueue,
    log_activity,
    pause_searches,
    purge_old_leads,
    reject_lead,
)
from openprospect.limits.api import can_run, next_delay, next_monthly_reset, record

logger = logging.getLogger(__name__)

PRIORITY = (
    "login",
    "qualify",
    "send_invite",
    "check_company",
    "visit_profile",
    "search_page",
    "check_acceptances",
)
# Waits before the 2nd and 3rd attempts. The 3rd failure is final.
RETRY_WAITS = (timedelta(minutes=5), timedelta(minutes=15))
MAX_CONSECUTIVE_ERRORS = 3
BROWSER_IDLE = timedelta(minutes=10)
BACKLOG_LIMIT = 100


def _read(key: str) -> str:
    return Setting.objects.filter(key=key).values_list("value", flat=True).first() or ""


def _write(key: str, value: str) -> None:
    Setting.objects.update_or_create(key=key, defaults={"value": value})


def recover() -> None:
    """A job left running by a crash runs again, except login: only the user starts it."""
    running = Job.objects.filter(status=Job.Status.RUNNING)
    running.filter(kind="login").update(status=Job.Status.FAILED, last_error="Interrompu")
    running.update(status=Job.Status.PENDING, started_at=None)


class Worker:
    def __init__(
        self,
        open_browser: Callable[[Account], Browser],
        clock: Callable[[], datetime] = timezone.now,
        rng: random.Random | None = None,
    ) -> None:
        self.open_browser = open_browser
        self.clock = clock
        self.rng = rng or random.Random()
        self.browser: Browser | None = None
        self.browser_used_at: datetime | None = None
        self.purged_on = None  # the day of the last retention purge

    def run(self) -> None:
        """Until Ctrl+C. Pause, resume and new jobs are seen within a second."""
        recover()
        try:
            while True:
                if not self.tick():
                    time.sleep(1)
        finally:
            self.close_browser()

    def tick(self) -> bool:
        """Run at most one job. False if there was nothing allowed to do."""
        now = self.clock()
        self._purge_once_a_day(now)
        self._schedule_acceptance_checks(now)
        if self.browser and now - self.browser_used_at >= BROWSER_IDLE:
            self.close_browser()
        job = self._claim(now)
        if job is None:
            return False
        self._execute(job)
        return True

    def close_browser(self) -> None:
        browser, self.browser = self.browser, None
        if browser is None:
            return
        try:
            browser.close()
        except Exception:
            logger.warning("Le navigateur ne s'est pas fermé proprement", exc_info=True)

    # --- Choosing a job ---

    def _claim(self, now: datetime) -> Job | None:
        pending = sorted(
            Job.objects.filter(
                status=Job.Status.PENDING, run_after__lte=now, kind__in=PRIORITY
            ).select_related("account", "lead__campaign"),
            key=lambda job: (PRIORITY.index(job.kind), job.run_after, job.pk),
        )
        refused: set[tuple[int, str]] = set()
        for job in pending:
            key = (job.account_id, job.kind)
            if key in refused:
                continue
            if self._waiting_delay(job, now) or not can_run(job.account, job.kind, now).allowed:
                refused.add(key)
                continue
            if self._held_by_campaign(job):
                continue
            claimed = Job.objects.filter(pk=job.pk, status=Job.Status.PENDING).update(
                status=Job.Status.RUNNING, started_at=now
            )
            if claimed:
                return job
        return None

    def _waiting_delay(self, job: Job, now: datetime) -> bool:
        if job.kind == "login" or not REGISTRY[job.kind].needs_browser:
            return False
        until = _read(f"next_browser_at:{job.account_id}")
        return bool(until) and now < datetime.fromisoformat(until)

    def _held_by_campaign(self, job: Job) -> bool:
        source = None
        if job.kind == "search_page":
            source = (
                Source.objects.filter(pk=job.payload.get("source_id"))
                .select_related("campaign")
                .first()
            )
        if job.lead:
            campaign = job.lead.campaign
        elif source:
            campaign = source.campaign
        else:
            return False
        if campaign.status != Campaign.Status.ACTIVE:
            return True
        if source is None:
            return False
        if source.status == Source.Status.PAUSED:
            return True
        waiting = campaign.leads.filter(
            status__in=(Lead.Status.COLLECTED, Lead.Status.INVITE_QUEUED)
        )
        return waiting.count() >= BACKLOG_LIMIT

    def _purge_once_a_day(self, now: datetime) -> None:
        """Retention (docs/SAFETY-LIMITS.md, section 8). Also runs once when the worker starts."""
        today = timezone.localtime(now).date()
        if self.purged_on == today:
            return
        self.purged_on = today
        count = purge_old_leads(now, settings.LEAD_RETENTION_DAYS)
        if count:
            days = settings.LEAD_RETENTION_DAYS
            logger.info("Purge : %s leads effacés après %s jours.", count, days)

    def _schedule_acceptance_checks(self, now: datetime) -> None:
        """At most one check_acceptances per account and per day."""
        midnight = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        accounts = Account.objects.filter(
            status=Account.Status.CONNECTED,
            invitations__status__in=(Invitation.Status.SENT, Invitation.Status.UNCONFIRMED),
        ).distinct()
        for account in accounts:
            today = account.jobs.filter(kind="check_acceptances", run_after__gte=midnight)
            if not today.exists():
                enqueue(account, "check_acceptances", run_after=now)

    # --- Running it ---

    def _execute(self, job: Job) -> None:
        spec = REGISTRY[job.kind]
        try:
            browser = self._browser_for(job.account) if spec.needs_browser else None
            for action in spec.actions:
                if action != "invite":  # send_invite records it just before the click
                    record(job.account, action, self.clock())
            new_jobs = get_handler(job.kind)(job, browser)
        except BlockedError as error:
            self._block(job, error.reason, error.detail)
        except SearchLimitReached:
            self._search_limit(job)
        except SkipLead as error:
            self._skip(job, str(error))
        except Exception as error:
            logger.exception("Le job %s a échoué", job)
            self._fail(job, f"{type(error).__name__}: {error}")
        else:
            self._succeed(job, new_jobs)
        finally:
            if spec.needs_browser:
                self.browser_used_at = self.clock()
                if job.kind != "login":
                    until = self.clock() + next_delay(job.account, self.rng)
                    _write(f"next_browser_at:{job.account_id}", until.isoformat())

    def _browser_for(self, account: Account) -> Browser:
        # v1 has a single account, hence a single browser.
        if self.browser is None:
            self.browser = self.open_browser(account)
            self.browser_used_at = self.clock()
        return self.browser

    def _update(self, job: Job, **fields) -> None:
        # A filter, not save(): the job may have been deleted with its lead meanwhile.
        Job.objects.filter(pk=job.pk, status=Job.Status.RUNNING).update(**fields)

    def _reset_errors(self, job: Job) -> None:
        _write(f"consecutive_errors:{job.account_id}", "0")

    @transaction.atomic
    def _succeed(self, job: Job, new_jobs: list[NewJob]) -> None:
        # Done first: enqueue would otherwise take this job for the next search page.
        self._update(job, status=Job.Status.DONE)
        for new in new_jobs:
            lead = Lead.objects.filter(pk=new.lead_id).first() if new.lead_id else None
            if new.lead_id and lead is None:
                continue
            enqueue(job.account, new.kind, lead=lead, payload=new.payload, run_after=self.clock())
        self._reset_errors(job)

    def _block(self, job: Job, reason: BlockReason, detail: str) -> None:
        if job.kind == "login":  # never relaunched without the user
            self._update(job, status=Job.Status.FAILED, last_error=mask(detail or str(reason)))
        else:
            self._update(job, status=Job.Status.PENDING, started_at=None)
        block_account(job.account, reason, detail)
        self._reset_errors(job)
        self.close_browser()

    def _search_limit(self, job: Job) -> None:
        if job.kind in ("send_invite", "check_acceptances"):
            self._block(job, BlockReason.RESTRICTED, "Limite de recherche inattendue.")
            return
        self._update(job, status=Job.Status.PENDING, started_at=None)
        pause_searches(job.account, next_monthly_reset(self.clock()))

    def _skip(self, job: Job, reason: str) -> None:
        self._update(job, status=Job.Status.DONE, last_error=mask(reason))
        self._reset_errors(job)
        lead = Lead.objects.filter(pk=job.lead_id).first()
        if lead is None or lead.status in (Lead.Status.INVITED, Lead.Status.ACCEPTED):
            return
        try:
            reject_lead(lead, reason)  # also drops the queued invitation
        except NotAllowed:
            return
        log_activity(job.account, f"Profil écarté : {reason}", lead=lead)

    def _fail(self, job: Job, error: str) -> None:
        # The browser may be the cause (window closed by hand): start afresh next time.
        self.close_browser()
        attempts = job.attempts + 1
        fields = {"attempts": attempts, "last_error": mask(error)}
        if job.kind == "login" or attempts > len(RETRY_WAITS):
            self._update(job, status=Job.Status.FAILED, **fields)
        else:
            run_after = self.clock() + RETRY_WAITS[attempts - 1]
            self._update(
                job, status=Job.Status.PENDING, started_at=None, run_after=run_after, **fields
            )
        log_activity(
            job.account,
            f"Erreur sur {job.kind} : {error}",
            level=ActivityLog.Level.WARN,
            lead=Lead.objects.filter(pk=job.lead_id).first(),
        )
        key = f"consecutive_errors:{job.account_id}"
        count = int(_read(key) or 0) + 1
        if count >= MAX_CONSECUTIVE_ERRORS:
            block_account(job.account, BlockReason.REPEATED_ERRORS, "3 erreurs de suite.")
            count = 0
        _write(key, str(count))
