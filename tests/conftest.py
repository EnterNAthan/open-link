import itertools

import pytest
from playwright.sync_api import sync_playwright

from openprospect.core import models
from openprospect.qualify.api import create_version
from tests.fake_browser import FakeBrowser

_sequence = itertools.count(1)

# A scenario is only valid with a title criterion.
DEFAULT_SPEC = {
    "summary": "",
    "criteria": [
        {"id": "c1", "kind": "title", "label": "Poste", "values": ["Developer"], "required": True}
    ],
}


@pytest.fixture(autouse=True)
def _force_dry_run(settings):
    settings.DRY_RUN = True


@pytest.fixture(scope="session")
def chromium():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def fake_browser(chromium):
    context = chromium.new_context(service_workers="block")
    yield FakeBrowser(context.new_page())
    context.close()


@pytest.fixture(params=["as recorded", "without view names"])
def both_markups(request, fake_browser):
    """Run a test on the captures twice: as they are, then without data-view-name."""
    fake_browser.strip_view_names = request.param == "without view names"


@pytest.fixture
def make_account(db):
    def make(**fields):
        fields.setdefault("label", "Test")
        fields.setdefault("status", models.Account.Status.CONNECTED)
        return models.Account.objects.create(**fields)

    return make


@pytest.fixture
def make_campaign(make_account):
    def make(account=None, spec=None, **fields):
        scenario = models.Scenario.objects.create(name=f"Scenario {next(_sequence)}")
        create_version(scenario, spec or DEFAULT_SPEC, threshold=70)
        fields.setdefault("name", scenario.name)
        return models.Campaign.objects.create(
            account=account or make_account(), scenario=scenario, **fields
        )

    return make


@pytest.fixture
def make_lead(make_campaign):
    def make(campaign=None, **fields):
        public_id = fields.setdefault("public_id", f"person-{next(_sequence)}")
        fields.setdefault("profile_url", f"https://www.linkedin.com/in/{public_id}/")
        fields.setdefault("full_name", f"Person {public_id}")
        fields.setdefault("status", models.Lead.Status.COLLECTED)
        return models.Lead.objects.create(campaign=campaign or make_campaign(), **fields)

    return make
