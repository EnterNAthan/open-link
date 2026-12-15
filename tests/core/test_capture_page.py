import io
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from openprospect.core.anonymize import anonymize_page
from openprospect.core.management.commands import capture_page

PAGE = """<html><head><title>Jeanne Martin | LinkedIn</title></head><body>
<h1>Jeanne Martin</h1>
<button aria-label="Invitation en attente"><span>Invitation en attente</span></button>
<button><span>Se connecter</span></button>
<div role="menu"><div role="menuitem">Message privé</div></div>
<button>Écrire à Jeanne</button>
<p>Texte libre hors bouton</p>
<div id="host"><template shadowrootmode="open"><button>Caché</button></template></div>
</body></html>"""


def test_control_labels_are_reported():
    result = anonymize_page(PAGE, ["Jeanne Martin"])

    assert result.kept == ["Se connecter"]
    assert set(result.replaced) == {"Invitation en attente", "Message privé", "Écrire à Jeanne"}
    assert result.locked == {"Écrire à Jeanne"}


def test_chosen_labels_are_kept_but_never_a_typed_name():
    keep = ["Invitation en attente", "Message privé", "Écrire à Jeanne"]

    result = anonymize_page(PAGE, ["Jeanne Martin"], keep)

    assert 'aria-label="Invitation en attente"' in result.html
    assert "<span>Invitation en attente</span>" in result.html
    assert ">Message privé</div>" in result.html
    assert "Jeanne" not in result.html


@pytest.fixture
def run_capture(chromium, monkeypatch, tmp_path):
    """Run the command on an invented page, offline, with scripted terminal answers."""

    def run(page_source: str, answers: list[str]):
        context = chromium.new_context()
        context.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html; charset=utf-8", body=page_source
            ),
        )
        browser_type = SimpleNamespace(launch_persistent_context=lambda *a, **k: context)

        @contextmanager
        def fake_playwright():
            yield SimpleNamespace(chromium=browser_type)

        output, prompts, replies = io.StringIO(), [], iter(answers)

        def fake_input(prompt=""):
            prompts.append(prompt)
            assert not list(tmp_path.iterdir()), "asked after writing"
            return next(replies)

        monkeypatch.setattr(capture_page, "sync_playwright", fake_playwright)
        monkeypatch.setattr(capture_page, "TARGET_DIR", tmp_path)
        monkeypatch.setattr("builtins.input", fake_input)
        call_command("capture_page", "demo", stdout=output)
        files = list(tmp_path.iterdir())
        assert [f.name for f in files] == ["demo.html"]
        return files[0].read_text(encoding="utf-8"), output.getvalue(), prompts

    return run


def test_command_asks_which_labels_to_keep_before_writing(run_capture):
    # Replaced labels are numbered in page order: 1 is "Invitation en attente".
    saved, output, prompts = run_capture(PAGE, ["", "Jeanne Martin", "abc", "1"])

    assert "Se connecter" in output
    assert "1. Invitation en attente" in output
    assert "Message privé" in output
    assert "shadow DOM" in output
    assert len(prompts) == 4  # display, names, invalid choice, choice
    assert "Invitation en attente" in saved
    assert "Message privé" not in saved
    assert "Jeanne" not in saved


def test_command_does_not_warn_without_shadow_dom(run_capture):
    saved, output, prompts = run_capture("<button>Se connecter</button>", ["", ""])

    assert "shadow DOM" not in output
    assert len(prompts) == 2  # nothing replaced, nothing to choose


def test_hidden_elements_are_marked_without_touching_the_page(chromium):
    page = chromium.new_page()
    page.set_content(
        "<style>.x{display:none}.y{visibility:hidden}</style>"
        '<p class="x">· 1st<b>in</b></p><p>· 2nd</p><p class="y">z</p>'
    )
    before = page.content()
    source, _ = capture_page.Command()._read(page)
    assert page.content() == before
    html = anonymize_page(source).html
    assert '<p class="x" data-capture-hidden="true">· 1st' in html
    assert "<p>· 2nd</p>" in html
    assert '<p class="y" data-capture-hidden="true">' in html
    assert html.count("data-capture-hidden") == 2  # only the topmost hidden element
