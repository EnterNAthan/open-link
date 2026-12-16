from pathlib import Path

from openprospect.linkedin import selectors


def test_no_selector_relies_on_view_names():
    """LinkedIn dropped data-view-name from its pages: it must not come back here."""
    assert "data-view-name" not in Path(selectors.__file__).read_text(encoding="utf-8")
