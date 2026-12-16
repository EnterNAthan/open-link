"""Browser handlers: login and visit_profile. Brick 02."""

import re
import time
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone
from playwright.sync_api import Error as PlaywrightError

from openprospect.core.contracts import BlockedError, Browser, NewJob, SkipLead
from openprospect.core.models import Account, ActivityLog, Job, Lead
from openprospect.core.services import is_excluded, log_activity
from openprospect.linkedin import readcheck, urls
from openprospect.linkedin import selectors as sel
from openprospect.linkedin.profile import ProfileParseError, parse_profile

LOGIN_TIMEOUT_SECONDS = 600  # the user has 10 minutes to reach their feed
LOGIN_POLL_SECONDS = 2
PROFILE_WAIT_MS = 20_000
FEED_PATH = "/feed"


def login(job: Job, browser: Browser | None) -> list[NewJob]:
    """Open LinkedIn and wait for the user to reach their feed. Reads no form field."""
    assert browser is not None
    try:
        browser.open(urls.LINKEDIN + "/")
    except BlockedError:
        pass  # the user is here to log in or to clear a block: the guard is not for them
    deadline = time.monotonic() + LOGIN_TIMEOUT_SECONDS
    while not urlsplit(browser.page.url).path.startswith(FEED_PATH):
        if time.monotonic() >= deadline:
            log_activity(
                job.account,
                "Connexion non terminée au bout de 10 minutes. Relancez-la quand vous êtes prêt.",
                level=ActivityLog.Level.WARN,
            )
            return []
        # Not time.sleep: only Playwright calls let page.url follow the user's navigation.
        browser.page.wait_for_timeout(LOGIN_POLL_SECONDS * 1000)
    browser.check()  # still restricted ? then the account is not usable
    _mark_connected(job.account)
    return []


def _mark_connected(account: Account) -> None:
    """A blocked or paused account keeps its status: only « Reprendre » changes it."""
    now = timezone.now()
    accounts = Account.objects.filter(pk=account.pk)
    accounts.filter(connected_at__isnull=True).update(connected_at=now)
    if accounts.filter(status=Account.Status.DISCONNECTED).update(status=Account.Status.CONNECTED):
        log_activity(account, "Compte LinkedIn connecté.")


def is_missing(page) -> bool:
    """True if LinkedIn says this profile does not exist (address or text)."""
    if sel.PROFILE_NOT_FOUND_URL in urlsplit(page.url).path:
        return True
    texts = page.evaluate(
        "(s) => [document.title, ...[...document.querySelectorAll(s)]"
        ".filter((e) => e.checkVisibility()).map((e) => e.innerText)]",
        sel.GUARD_TEXT_AREAS,
    )
    text = "\n".join(texts).replace("’", "'")
    return any(re.search(p, text, re.IGNORECASE) for p in sel.PROFILE_NOT_FOUND_TEXT)


def expect_profile_page(page) -> None:
    """Right after `open`: a missing profile is skipped, any other unexpected address blocks."""
    if sel.PROFILE_NOT_FOUND_URL in urlsplit(page.url).path:
        raise SkipLead("Profil introuvable.")
    readcheck.check_landing(page, "profile")


def visit_profile(job: Job, browser: Browser | None) -> list[NewJob]:
    """Qualify-first path: read the profile of a collected lead, then qualify it."""
    assert browser is not None
    lead = Lead.objects.select_related("campaign").filter(pk=job.lead_id).first()
    if lead is None:
        return []
    browser.open(lead.profile_url)
    page = browser.page
    expect_profile_page(page)
    try:
        page.wait_for_selector(sel.PROFILE_TOP_CARD, state="visible", timeout=PROFILE_WAIT_MS)
    except PlaywrightError:
        if is_missing(page):
            raise SkipLead("Profil introuvable.") from None
        raise ProfileParseError("Le profil ne s'est pas affiché.") from None
    browser.read()
    profile = parse_profile(page)
    account = lead.campaign.account
    readcheck.seen(account, "profile_experience", bool(profile.experiences))
    readcheck.seen(account, "profile_headline", bool(profile.headline))

    found_id = urls.public_id(page.url)
    if found_id and not urls.same_person(found_id, lead.public_id):
        _follow_redirect(lead, found_id)
    if profile.connection == "connected":
        raise SkipLead("Déjà en relation.")
    if profile.connection == "pending":
        raise SkipLead("Invitation déjà en attente.")

    position = profile.current_position
    # update(), not save(): a human may have rejected the lead while the page was open.
    leads = Lead.objects.filter(pk=lead.pk).exclude(status=Lead.Status.SKIPPED)
    leads.update(
        profile=profile.to_dict(),
        full_name=profile.full_name,
        headline=profile.headline,
        location=profile.location,
        company_name=position.company,
        company_url=position.company_url,
    )
    leads.filter(status=Lead.Status.COLLECTED).update(status=Lead.Status.EXTRACTED)
    return [NewJob("qualify", lead_id=lead.pk)]


@transaction.atomic
def _follow_redirect(lead: Lead, new_id: str) -> None:
    """LinkedIn sent us to another identifier: the same person, renamed, or someone else's."""
    twin = Lead.objects.filter(campaign=lead.campaign, public_id__iexact=new_id)
    if twin.exclude(pk=lead.pk).exists():
        raise SkipLead("Doublon : ce profil est déjà dans la campagne.")
    if is_excluded(new_id):
        raise SkipLead("Personne supprimée : elle n'est plus collectée.")
    lead.public_id = new_id
    lead.profile_url = urls.profile_url(new_id)
    lead.save(update_fields=["public_id", "profile_url"])
