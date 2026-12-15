import io
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from openprospect.core.management.commands import capture_page

ALL_PAGES = [
    "profile_connect", "profile_more", "profile_pending", "profile_connected", "invite_modal",
    "search_results", "search_empty", "company_found", "company_none", "connections",
    "company_people",
]

FIRST = """<h1>Jeanne Martin</h1><button>Invitation en attente</button>
<button>Se connecter</button>"""
SECOND = """<h1>Jeanne Martin</h1><button>Invitation en attente</button>"""


@pytest.fixture
def guided(chromium, monkeypatch, tmp_path):
    """Run the guided mode offline. Answers are strings, or (html, string) to change page."""
    state = SimpleNamespace(launches=0, requests=[], prompts=[], output="", context=None)
    target = tmp_path / "captures"

    def launch(*args, **kwargs):
        state.launches += 1
        state.context = chromium.new_context()

        def serve(route):
            state.requests.append(route.request.url)
            route.fulfill(content_type="text/html; charset=utf-8", body="<p>feed</p>")

        state.context.route("**/*", serve)
        return state.context

    @contextmanager
    def fake_playwright():
        yield SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=launch))

    monkeypatch.setattr(capture_page, "sync_playwright", fake_playwright)
    monkeypatch.setattr(capture_page, "TARGET_DIR", target)

    def run(*answers):
        replies, output = iter(answers), io.StringIO()

        def fake_input(prompt=""):
            state.prompts.append(prompt)
            reply = next(replies)
            if isinstance(reply, tuple):
                # The user displays a page by hand before pressing Enter.
                state.context.pages[0].set_content(reply[0])
                return reply[1]
            return reply

        monkeypatch.setattr("builtins.input", fake_input)
        call_command("capture_page", stdout=output)
        assert next(replies, None) is None, "unused answers"
        state.output = output.getvalue()
        return state

    run.target = target
    return run


def test_pages_come_from_the_todo_file():
    pages = capture_page.guided_pages()

    assert [name for name, _ in pages] == ALL_PAGES
    assert dict(pages)["search_empty"] == "recherche sans résultat"


def test_guided_run_reuses_names_and_labels_and_only_reads(guided):
    state = guided(
        (FIRST, ""), "Jeanne Martin", "1",  # profile_connect
        "x", (SECOND, ""), "",  # profile_more: invalid key, then no new name, nothing to choose
        "p",  # profile_pending
        "q",  # profile_connected
    )

    assert sorted(f.name for f in guided.target.iterdir()) == [
        "profile_connect.html",
        "profile_more.html",
    ]
    for file in guided.target.iterdir():
        saved = file.read_text(encoding="utf-8")
        assert "Invitation en attente" in saved
        assert "Personne 1" in saved and "Jeanne" not in saved
    assert state.launches == 1
    assert state.requests == ["https://www.linkedin.com/"]
    assert "profil avec bouton « Se connecter » visible" in state.output
    assert "[4/11] profile_connected" in state.output and "[5/11]" not in state.output
    assert "Reste à enregistrer : profile_pending, profile_connected" in state.output


def test_guided_run_skips_saved_pages(guided):
    guided.target.mkdir()
    (guided.target / "profile_connect.html").write_text("earlier", encoding="utf-8")

    state = guided((SECOND, ""), "", "", "q")

    assert (guided.target / "profile_connect.html").read_text(encoding="utf-8") == "earlier"
    assert (guided.target / "profile_more.html").exists()
    assert "[2/11] profile_more" in state.output


def test_guided_run_with_everything_saved_opens_no_browser(guided):
    guided.target.mkdir()
    for name in ALL_PAGES:
        (guided.target / f"{name}.html").write_text("", encoding="utf-8")

    state = guided()

    assert state.launches == 0 and state.prompts == []


class _Tab:
    def __init__(self, name: str, focused: bool):
        self.name, self.focused, self.url = name, focused, f"https://example.test/{name}"

    def title(self) -> str:
        return self.name

    def is_closed(self) -> bool:
        return False

    def evaluate(self, script: str) -> bool:
        assert script == "document.hasFocus()"
        return self.focused


def _context(*tabs, sent: list):
    session = SimpleNamespace(send=lambda method, params: sent.append((method, params)))
    return SimpleNamespace(pages=list(tabs), new_cdp_session=lambda page: session)


def test_active_tab_is_the_focused_one():
    sent = []
    tabs = _Tab("a", False), _Tab("b", True), _Tab("c", False)

    assert capture_page.Command()._active_tab(_context(*tabs, sent=sent), {}) is tabs[1]
    assert sent == [("Emulation.setFocusEmulationEnabled", {"enabled": False})] * 3


def test_single_tab_needs_no_focus_check():
    sent = []
    tab = _Tab("a", False)

    assert capture_page.Command()._active_tab(_context(tab, sent=sent), {}) is tab
    assert sent == []


@pytest.mark.parametrize("focused", [False, True])
def test_ambiguous_focus_asks_which_tab(monkeypatch, focused):
    tabs = _Tab("a", focused), _Tab("b", focused)
    answers = iter(["9", "2"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    command = capture_page.Command(stdout=io.StringIO())

    assert command._active_tab(_context(*tabs, sent=[]), {}) is tabs[1]
