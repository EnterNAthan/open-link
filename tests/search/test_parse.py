import pytest

from openprospect.search import parse
from openprospect.search.parse import is_empty_search, parse_search, public_id_of, result_count
from tests.search.conftest import EMPTY_PAGE, UNREADABLE_PAGE, result_page

URL = "https://www.linkedin.com/search/results/people/?keywords=x"


@pytest.fixture
def show(fake_browser):
    def go(source: str):
        fake_browser.pages[URL] = source
        fake_browser.open(URL)
        return fake_browser.page

    return go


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
