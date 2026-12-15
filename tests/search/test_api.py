from urllib.parse import parse_qs, urlsplit

import pytest

from openprospect.search.api import build_search_url, page_url, validate_search_url

BASE = "https://www.linkedin.com/search/results/people/"


def test_build_search_url_encodes_a_hard_query():
    query = '"Lead Développeur" OR "Tech Lead" & Café/Paris'
    url = build_search_url(query)
    assert url.startswith(BASE + "?keywords=")
    assert "&" not in url.split("keywords=")[1]
    assert parse_qs(urlsplit(url).query) == {"keywords": [query]}


def test_validate_accepts_a_people_search_and_cleans_it():
    url = f"{BASE}?keywords=devops&geoUrn=%5B%22105015875%22%5D&page=3#top"
    assert validate_search_url(url) == f"{BASE}?keywords=devops&geoUrn=%5B%22105015875%22%5D"


def test_validate_accepts_a_missing_trailing_slash():
    assert validate_search_url("https://www.linkedin.com/search/results/people?keywords=a") == (
        f"{BASE}?keywords=a"
    )


@pytest.mark.parametrize(
    "url",
    [
        "",
        "https://example.com/search/results/people/?keywords=a",
        "https://www.linkedin.com.evil.com/search/results/people/",
        "https://www.linkedin.com@evil.com/search/results/people/",
        "https://user@www.linkedin.com/search/results/people/",
        "https://evil.com/?u=https://www.linkedin.com/search/results/people/",
        "http://www.linkedin.com/search/results/people/",
        "https://www.linkedin.com/search/results/companies/?keywords=a",
        "https://www.linkedin.com/search/results/people/../companies/",
        "https://www.linkedin.com/in/someone/",
        "https://www.linkedin.com:8443/search/results/people/",
        "javascript:alert(1)",
        "//www.linkedin.com/search/results/people/",
    ],
)
def test_validate_refuses_anything_else(url):
    with pytest.raises(ValueError):
        validate_search_url(url)


def test_page_url_keeps_page_one_and_sets_the_others():
    url = build_search_url("dev")
    assert page_url(url, 1) == url
    assert parse_qs(urlsplit(page_url(url, 3)).query) == {"keywords": ["dev"], "page": ["3"]}
    assert parse_qs(urlsplit(page_url(page_url(url, 2), 3)).query)["page"] == ["3"]
