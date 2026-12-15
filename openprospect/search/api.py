"""Public functions of the search brick (docs/CONTRACTS.md)."""

from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

PEOPLE_SEARCH_URL = "https://www.linkedin.com/search/results/people/"

_HOST = "www.linkedin.com"
_PATH = "/search/results/people"


def build_search_url(query: str) -> str:
    """Text query to a "People" search. The location is not a URL filter: see SCOPE-V1."""
    return f"{PEOPLE_SEARCH_URL}?keywords={quote(query.strip(), safe='')}"


def validate_search_url(url: str) -> str:
    """Cleaned URL of a "People" search. ValueError for anything else.

    The worker opens this address, so only that exact page is accepted. `page` is removed:
    the handler pages by itself.
    """
    parts = urlsplit(url.strip())
    # `.port` raises ValueError on a malformed port, which is the right answer too.
    if (
        parts.scheme != "https"
        or parts.hostname != _HOST
        or parts.port not in (None, 443)
        or parts.username
        or parts.password
        or parts.path.rstrip("/") != _PATH
    ):
        raise ValueError("L'adresse doit être une recherche « Personnes » de LinkedIn.")
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "page"]
    return urlunsplit(("https", _HOST, f"{_PATH}/", urlencode(query), ""))


def page_url(search_url: str, page: int) -> str:
    """The address of one result page. Page 1 is the URL itself."""
    if page <= 1:
        return search_url
    parts = urlsplit(search_url)
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "page"]
    query.append(("page", str(page)))
    return urlunsplit(parts._replace(query=urlencode(query)))
