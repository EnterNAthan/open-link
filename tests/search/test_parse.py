import json
from pathlib import Path

import pytest

from openprospect.search import parse
from openprospect.search.parse import (
    is_empty_search,
    parse_search,
    public_id_of,
    result_count,
    unreadable_reason,
)
from tests.search.conftest import (
    EMPTY_PAGE,
    UNREADABLE_PAGE,
    direct_result_page,
    result_page,
)

URL = "https://www.linkedin.com/search/results/people/?keywords=x"


@pytest.fixture
def show(fake_browser):
    def go(source: str):
        fake_browser.pages[URL] = source
        fake_browser.open(URL)
        return fake_browser.page

    return go


GOLDEN = json.loads(
    (Path(__file__).parent.parent / "captures_golden.json").read_text(encoding="utf-8")
)


@pytest.mark.usefixtures("both_markups")
@pytest.mark.parametrize("name", [n for n in GOLDEN if n.startswith(("search", "company"))])
def test_search_captures_read_as_before_the_markup_change(show, name):
    """Golden values were produced by the reader that relied on data-view-name."""
    page = show(name)
    count, empty, cards = GOLDEN[name]
    assert [vars(card) for card in parse_search(page)] == cards
    assert (result_count(page), is_empty_search(page)) == (count, empty)
    assert unreadable_reason(page, parse_search(page)) == ""


def test_search_capture_without_view_names(show):
    page = show("search_direct")
    cards = parse_search(page)
    assert len(cards) == result_count(page) == 10
    assert [c.profile_url for c in cards] == [
        f"https://www.linkedin.com/in/personne-{n}/" for n in range(1, 11)
    ]
    # Never the mutual connections, which are "links" of the same card.
    assert [c.full_name for c in cards] == [f"Personne {n}" for n in range(1, 11)]
    assert (cards[0].headline, cards[0].location) == ("Texte fictif 7", "Texte fictif 8")
    assert (cards[9].headline, cards[9].location) == ("Texte fictif 21", "Texte fictif 8")
    assert not is_empty_search(page)


@pytest.mark.parametrize("hidden_id", ["", "hidden"])
def test_anonymous_cards_without_view_names_are_ignored(show, hidden_id):
    page = show(
        direct_result_page(
            [
                ("ana", "Ana Martin", "Lead Developer", "Lyon"),
                (hidden_id, "LinkedIn Member", "Developer", "Paris"),
                (hidden_id, "Utilisateur LinkedIn", "Developer", "Paris"),
            ]
        )
    )
    cards = parse_search(page)
    assert [(c.full_name, c.headline, c.location) for c in cards] == [
        ("Ana Martin", "Lead Developer", "Lyon")
    ]
    assert result_count(page) == 3


def test_a_name_that_is_not_a_link_is_never_replaced_by_a_mutual_connection(show):
    html = direct_result_page([("ana", "Ana Martin", "Developer", "Lyon")])
    page = show(html.replace('<span role="link">Ana Martin</span>', "<span>Ana Martin</span>"))
    assert parse_search(page) == []
    assert unreadable_reason(page, []) != ""


def test_search_results_capture(show):
    page = show("search_results")
    cards = parse_search(page)
    assert len(cards) == result_count(page) == 10
    first = cards[0]
    assert first.profile_url == "https://www.linkedin.com/in/personne-1/"
    assert first.full_name == "Personne 3"
    assert first.headline == "Texte fictif 23"
    assert first.location == "Texte fictif 24"
    assert not is_empty_search(page)
    # A card of people to follow (no "Connect" button) is still a person to collect.
    assert "https://www.linkedin.com/in/personne-16/" in {c.profile_url for c in cards}
    assert len({c.profile_url for c in cards}) == 10


@pytest.mark.parametrize("name", ["search_empty", "company_none"])
def test_empty_captures(show, name):
    page = show(name)
    assert parse_search(page) == []
    assert is_empty_search(page)


def test_company_search_capture_has_the_same_cards(show):
    assert len(parse_search(show("company_found"))) > 0


def test_anonymous_cards_and_foreign_links_are_ignored(show):
    page = show(
        result_page(
            [
                ("ana", "Ana Martin", "Lead Developer", "Lyon"),
                ("hidden", "LinkedIn Member", "Developer", "Paris"),
                ("masque", "Utilisateur LinkedIn", "Developer", "Paris"),
            ]
        )
    )
    cards = parse_search(page)
    assert [c.full_name for c in cards] == ["Ana Martin"]
    assert result_count(page) == 3


def test_profile_url_is_normalised(show):
    page = show(
        result_page([("ana", "Ana", "", "")]).replace(
            'href="/in/ana/"', 'href="https://www.linkedin.com/in/ana?miniProfileUrn=x&trk=y"'
        )
    )
    assert parse_search(page)[0].profile_url == "https://www.linkedin.com/in/ana/"


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("/in/ana/", "ana"),
        ("/in/andr%C3%A9-test/", "andré-test"),
        ("https://www.linkedin.com/in/andr%C3%A9/?trk=x", "andré"),
        ("/in/ana", "ana"),
        ("/in/ana-martin-12a/?trk=x", "ana-martin-12a"),
        ("https://www.linkedin.com/in/ana/", "ana"),
        ("https://evil.com/in/ana/", None),
        ("/company/acme/", None),
        ("/in/ana/details/", None),
        ("", None),
        (None, None),
    ],
)
def test_public_id_of(href, expected):
    assert public_id_of(href) == expected


def test_unreadable_page_is_neither_empty_nor_a_result(show, monkeypatch):
    monkeypatch.setattr(parse, "READY_TIMEOUT_MS", 50)
    page = show(UNREADABLE_PAGE)
    parse.wait_for_results(page)
    assert parse_search(page) == []
    assert not is_empty_search(page)
    assert result_count(page) == 0


def test_empty_state_is_found_in_french(show):
    assert is_empty_search(show(EMPTY_PAGE.replace("No results found", "Aucun résultat trouvé")))


def test_accented_profile_is_decoded_for_the_id_and_encoded_in_the_url(show):
    card = parse_search(show(result_page([("andr%C3%A9-test", "André", "Dev", "Lyon")])))[0]
    assert card.profile_url == "https://www.linkedin.com/in/andr%C3%A9-test/"
    assert public_id_of(card.profile_url) == "andré-test"
