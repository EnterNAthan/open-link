import pytest

from openprospect.core.contracts import ProfileData
from openprospect.core.models import Campaign, Job, Lead
from openprospect.core.services import approve_lead
from openprospect.invites import handlers, page
from tests.invites.pages import profile_page

NAME = "Jean Test"
PUBLIC_ID = "jean-test"
URL = f"https://www.linkedin.com/in/{PUBLIC_ID}/"


@pytest.fixture(autouse=True)
def _short_waits(monkeypatch):
    monkeypatch.setattr(page, "MENU_WAIT_MS", 300)
    monkeypatch.setattr(page, "DIALOG_WAIT_S", 1.0)


@pytest.fixture(params=["en", "fr"])
def lang(request):
    return request.param


@pytest.fixture
def real_send(settings):
    settings.DRY_RUN = False


@pytest.fixture
def parsed(monkeypatch):
    """parse_profile belongs to brick 02: a stub returns `parsed.profile`."""

    class Stub:
        profile = ProfileData(full_name=NAME)
        calls = 0

    def parse(_page):
        Stub.calls += 1
        return Stub.profile

    Stub.calls = 0
    monkeypatch.setattr(handlers, "parse_profile", parse)
    return Stub


@pytest.fixture
def invite(make_campaign, make_lead):
    """invite(**campaign_fields) -> (lead, job): an approved lead, profile already read."""

    def make(read=True, public_id=PUBLIC_ID, full_name=NAME, **campaign):
        evaluated = campaign.get("flow") == Campaign.Flow.QUALIFY_FIRST
        lead = make_lead(
            make_campaign(**campaign),
            public_id=public_id,
            full_name=full_name,
            profile={"full_name": full_name} if read else {},
            status=Lead.Status.EVALUATED if evaluated else Lead.Status.COLLECTED,
        )
        approve_lead(lead, by_human=True)
        job = Job.objects.get(lead=lead, kind="send_invite")
        return lead, job

    return make


@pytest.fixture
def show(fake_browser):
    """show(html_or_kwargs): serve a profile page at the lead URL."""

    def serve(lang=None, kind=None, url=URL, html=None, **options):
        fake_browser.pages[url] = html or profile_page(lang, kind, **options)
        return fake_browser

    return serve

