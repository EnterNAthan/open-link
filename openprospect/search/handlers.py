"""Search jobs: collect people from a result page, check what a company employs."""

import logging
import re
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from django.db import transaction
from django.utils import timezone
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from openprospect.core import services
from openprospect.core.contracts import (
    BlockedError,
    Browser,
    Criterion,
    CriterionKind,
    NewJob,
    ProfileData,
    ScenarioSpec,
)
from openprospect.core.models import ActivityLog, Campaign, CompanyCheck, Job, Lead, Source
from openprospect.linkedin import readcheck, selectors
from openprospect.qualify.api import prescreen, titles_key
from openprospect.qualify.text import contains
from openprospect.search import parse
from openprospect.search.api import page_url
from openprospect.search.parse import (
    UnreadablePage,
    is_empty_search,
    parse_search,
    public_id_of,
    result_count,
    unreadable_reason,
    wait_for_results,
)

logger = logging.getLogger(__name__)

CHECK_VALIDITY = timedelta(days=90)
TECHNICAL_FAILURE_VALIDITY = timedelta(days=7)  # how far back a blocked run discards its guesses
TYPING_DELAY_MS = 60  # between keystrokes in the company search box

_COMPANY_BASE = re.compile(r"^https://www\.linkedin\.com/(?:company|school)/[^/?#]+")
# "2,721 associated members": a plain count. "1.2K" must not be read as 12.
_MEMBER_COUNT = re.compile(r"^\s*(\d{1,3}(?:[,.   ]\d{3})*|\d+)\s+\D")
_COMPANY_KINDS = (
    CriterionKind.COMPANY_HAS_TITLE,
    CriterionKind.COMPANY_LACKS_TITLE,
    CriterionKind.COMPANY_SIZE,
)


# --- search_page ---


def _next_source_jobs(campaign: Campaign, finished: Source) -> list[NewJob]:
    """Next source by position. A paused one is skipped."""
    following = (
        campaign.sources.filter(status__in=(Source.Status.PENDING, Source.Status.RUNNING))
        .exclude(pk=finished.pk)
        .order_by("position", "id")
        .first()
    )
    return [NewJob("search_page", payload={"source_id": following.pk})] if following else []


def _collect(source: Source, cards, spec: ScenarioSpec | None) -> list[Lead]:
    """Create the leads of one page, up to what the source may still collect."""
    campaign = source.campaign
    created: list[Lead] = []
    room = source.max_profiles - source.collected_count
    for card in cards:
        if len(created) >= room:
            break
        public_id = public_id_of(card.profile_url)
        if (
            public_id is None
            or services.is_excluded(public_id)
            or services.already_invited(public_id)
            or campaign.leads.filter(public_id__iexact=public_id).exists()
        ):
            continue
        refused = spec is not None and not prescreen(card, spec)
        created.append(
            Lead.objects.create(
                campaign=campaign,
                source=source,
                profile_url=card.profile_url,
                public_id=public_id,
                full_name=card.full_name,
                headline=card.headline,
                location=card.location,
                status=Lead.Status.SKIPPED if refused else Lead.Status.COLLECTED,
                status_reason="Pré-tri : ne correspond pas à la cible." if refused else "",
            )
        )
    return created


def search_page(job: Job, browser: Browser | None) -> list[NewJob]:
    assert browser is not None
    source = (
        Source.objects.select_related("campaign__account")
        .filter(pk=job.payload["source_id"])
        .first()
    )
    if source is None:  # deleted by the user: nothing left to collect
        return []
    if source.status in (Source.Status.DONE, Source.Status.FAILED):
        return []
    campaign = source.campaign
    version = campaign.scenario.versions.order_by("-number").first()
    spec = ScenarioSpec.from_dict(version.spec) if version else None

    browser.open(page_url(source.search_url, source.next_page))
    readcheck.check_landing(browser.page, "search")
    browser.read()
    wait_for_results(browser.page)
    cards = parse_search(browser.page)
    empty = not cards and is_empty_search(browser.page)
    problem = unreadable_reason(browser.page, cards)
    if not cards and not empty and result_count(browser.page) == 0:
        problem = "Aucun résultat ni message d'absence de résultat."
    # An error, not the end of the source: a changed page must not look like "no results".
    # Nothing is saved and next_page stays: the page is read again once repaired.
    readcheck.seen(campaign.account, "search_page", not problem)
    if problem:
        raise UnreadablePage(f"Page {source.next_page} de « {source.label} » illisible : {problem}")

    jobs: list[NewJob] = []
    with transaction.atomic():
        if not Source.objects.filter(pk=source.pk).exists():  # deleted while the page was read
            return []
        leads = _collect(source, cards, spec)
        source.collected_count += len(leads)
        source.next_page += 1
        finished = empty or source.collected_count >= source.max_profiles
        source.status = Source.Status.DONE if finished else Source.Status.RUNNING
        source.save(update_fields=["collected_count", "next_page", "status"])

        accepted = [lead for lead in leads if lead.status == Lead.Status.COLLECTED]
        if campaign.flow == Campaign.Flow.QUALIFY_FIRST:
            jobs += [NewJob("visit_profile", lead_id=lead.pk) for lead in accepted]
        elif campaign.invite_mode == Campaign.InviteMode.AUTO:
            for lead in accepted:
                try:
                    services.approve_lead(lead, by_human=False)
                except services.NotAllowed as error:
                    services.log_activity(
                        campaign.account, f"Invitation refusée : {error}", "warn", lead
                    )
    jobs += (
        _next_source_jobs(campaign, source)
        if finished
        else [NewJob("search_page", payload={"source_id": source.pk})]
    )
    return jobs


# --- check_company ---


def _company_base(company_url: str) -> str | None:
    match = _COMPANY_BASE.match(company_url.strip())
    return match.group(0) if match else None


def _titles_query(criterion: Criterion) -> str:
    """Boolean keywords: "DevOps" OR "Site Reliability Engineer"."""
    values = dict.fromkeys(v.replace('"', "").strip() for v in criterion.values)
    return " OR ".join(f'"{value}"' for value in values if value)


def _member_count(page: Page) -> int | None:
    heading = (
        page.locator(selectors.COMPANY_HEADING)
        .filter(has_text=re.compile(selectors.COMPANY_MEMBER_COUNT, re.IGNORECASE))
        .first
    )
    try:
        heading.wait_for(state="visible", timeout=parse.READY_TIMEOUT_MS)
    except PlaywrightTimeout:
        return None
    match = _MEMBER_COUNT.match(heading.inner_text())
    return int(re.sub(r"\D", "", match.group(1))) if match else None


def _filtered_on_a_company(url: str) -> bool:
    """True if LinkedIn redirected to a "People" search with a non-empty currentCompany."""
    parts = urlsplit(url)
    if parts.path.rstrip("/") != "/search/results/people":
        return False
    value = "".join(parse_qs(parts.query).get("currentCompany", []))
    return bool(value.strip(" []\"'"))


def _search_members(browser: Browser, criterion: Criterion) -> bool:
    """Type the titles in the company search box. False if LinkedIn did not redirect properly.

    The internal company number is only known after the redirect: it is never guessed.
    """
    page = browser.page
    box = page.get_by_role(
        "textbox", name=re.compile(selectors.COMPANY_MEMBER_SEARCH_NAME, re.IGNORECASE)
    )
    if box.count() == 0:
        return False
    browser.click(box.first)
    box.first.press_sequentially(_titles_query(criterion), delay=TYPING_DELAY_MS)
    box.first.press("Enter")
    try:
        page.wait_for_url(re.compile(r"/search/results/people/"), timeout=parse.READY_TIMEOUT_MS)
    except PlaywrightTimeout:
        return False
    browser.check()
    wait_for_results(page)
    return _filtered_on_a_company(page.url)


def _check_titles(browser: Browser, criterion: Criterion) -> tuple[str, int | None]:
    """(result, match_count) read on the single results page the box redirects to.

    match_count is None when the page could not be read: a technical failure, not an answer.
    """
    if not _search_members(browser, criterion):
        return CompanyCheck.Result.UNKNOWN, None
    cards = parse_search(browser.page)
    if unreadable_reason(browser.page, cards):
        return CompanyCheck.Result.UNKNOWN, None
    if cards:
        matching = sum(any(contains(c.headline, v) for v in criterion.values) for c in cards)
        return (CompanyCheck.Result.FOUND if matching else CompanyCheck.Result.UNKNOWN), matching
    if is_empty_search(browser.page):
        return CompanyCheck.Result.NOT_FOUND, 0
    return CompanyCheck.Result.UNKNOWN, None


def check_company(job: Job, browser: Browser | None) -> list[NewJob]:
    assert browser is not None
    lead = Lead.objects.select_related("campaign__account", "campaign__scenario").get(
        pk=job.lead_id
    )
    account = lead.campaign.account
    version = lead.campaign.scenario.versions.order_by("-number").first()
    criterion = next(
        (
            c
            for c in ScenarioSpec.from_dict(version.spec).criteria
            if c.id == job.payload.get("criterion_id")
        ),
        None,
    )
    if criterion is None or criterion.kind not in _COMPANY_KINDS:
        raise ValueError(f"Critère d'entreprise introuvable : {job.payload.get('criterion_id')}")

    # The key must be the one qualify reads back, or it would ask again forever.
    profile = ProfileData.from_dict(lead.profile)
    company_url = lead.company_url or profile.current_position.company_url
    key = titles_key(criterion)
    follow_up = [NewJob("qualify", lead_id=lead.pk)]
    recent = CompanyCheck.objects.filter(
        company_url=company_url, titles_key=key, checked_at__gte=timezone.now() - CHECK_VALIDITY
    )
    if recent.exists():
        return follow_up
    base = _company_base(company_url)
    if base is None:
        services.log_activity(
            account, "Vérification d'entreprise impossible : adresse inconnue.", "warn", lead
        )
        return follow_up

    # The tab shows the member count (read for every criterion) before any search.
    browser.open(f"{base}/people/")
    readcheck.check_landing(browser.page, "company")
    browser.read()
    member_count = _member_count(browser.page)  # None: hidden count, or not a company page
    if criterion.kind == CriterionKind.COMPANY_SIZE:
        result = CompanyCheck.Result.UNKNOWN if member_count is None else CompanyCheck.Result.FOUND
        match_count = None
    else:
        result, match_count = _check_titles(browser, criterion)
    if result == CompanyCheck.Result.UNKNOWN:
        services.log_activity(
            account,
            f"Entreprise {base} : résultat incertain pour « {criterion.label} ».",
            ActivityLog.Level.INFO,
            lead,
        )
    CompanyCheck.objects.update_or_create(
        company_url=company_url,
        titles_key=key,
        defaults={
            "result": result,
            "match_count": match_count,
            "member_count": member_count,
            "checked_at": timezone.now(),
        },
    )
    if criterion.kind != CriterionKind.COMPANY_SIZE:  # a hidden headcount is not a failure
        _count_company_read(account, ok=match_count is not None)
    return follow_up


def _count_company_read(account, ok: bool) -> None:
    """A search that could not be read, several times: forget those guesses, then block.

    The guesses are `unknown` kept 90 days: without this, qualify would trust them.
    """
    try:
        readcheck.seen(account, "company_search", ok)
    except BlockedError:
        CompanyCheck.objects.filter(
            result=CompanyCheck.Result.UNKNOWN,
            match_count__isnull=True,
            checked_at__gte=timezone.now() - TECHNICAL_FAILURE_VALIDITY,
        ).exclude(titles_key="").delete()
        raise
