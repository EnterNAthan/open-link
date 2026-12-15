import pytest

from openprospect.core import services
from openprospect.core.models import Source
from openprospect.search import handlers
from openprospect.search.api import build_search_url

SEARCH_URL = build_search_url("developer")


def result_page(people: list[tuple[str, str, str, str]]) -> str:
    """A "People" results page with the markup of testdata/linkedin/search_results.html.

    people: (public_id, name, headline, location).
    """
    cards = "".join(
        f"""<div role="listitem"><div data-view-name="people-search-result">
        <a tabindex="0" href="/in/{public_id}/"><div>{name}</div></a>
        <p><a href="/in/{public_id}/" data-view-name="search-result-lockup-title">{name}</a>
        <span> 2nd</span></p>
        <div><p><span>{headline}</span></p></div>
        <div><p><span>{location}</span></p></div>
        </div></div>"""
        for public_id, name, headline, location in people
    )
    return f'<html><body><main id="workspace"><div role="list">{cards}</div></main></body></html>'


EMPTY_PAGE = '<html><body><main id="workspace"><h2>No results found</h2></main></body></html>'
UNREADABLE_PAGE = "<html><body><main id='workspace'><p>Something else</p></main></body></html>"


@pytest.fixture
def make_source(db):
    def make(campaign, **fields):
        fields.setdefault("label", "Developers")
        fields.setdefault("search_url", SEARCH_URL)
        return Source.objects.create(campaign=campaign, **fields)

    return make


@pytest.fixture
def run_job():
    """Run one handler the way the worker would, on a fresh job."""

    def run(handler, browser, account, kind, lead=None, **payload):
        job = services.enqueue(account, kind, lead=lead, payload=payload)
        return handler(job, browser)

    return run


@pytest.fixture(autouse=True)
def _no_typing_delay(monkeypatch):
    monkeypatch.setattr(handlers, "TYPING_DELAY_MS", 0)


def people_tab(
    results_url: str,
    heading: str = "2,721 associated members",
    label: str | None = "Search associated members by keyword",
    capture: str | None = None,
) -> str:
    """A company "People" tab whose search box redirects, on Enter, to results_url + the text.

    With capture, the real page is used and only the redirect script is added.
    """
    script = (
        '<script>document.addEventListener("keydown", (event) => {'
        'if (event.key === "Enter" && event.target.tagName === "INPUT") '
        f'location.href = "{results_url}" + encodeURIComponent(event.target.value);}});</script>'
    )
    if capture:
        from tests.fake_browser import TESTDATA

        html = (TESTDATA / f"{capture}.html").read_text(encoding="utf-8")
        return html.replace("</body>", script + "</body>")
    box = f'<input type="text" aria-label="{label}">' if label else ""
    return (
        '<html><body><main><div data-view-name="all-people-section">'
        f"<h2>{heading}</h2></div>{box}</main>{script}</body></html>"
    )
