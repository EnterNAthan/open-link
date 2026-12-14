"""Brick 03."""

from urllib.parse import quote

PEOPLE_SEARCH_URL = "https://www.linkedin.com/search/results/people/"


def build_search_url(query: str) -> str:
    """Simple version until brick 03."""
    return f"{PEOPLE_SEARCH_URL}?keywords={quote(query)}"


def validate_search_url(url: str) -> str:
    raise NotImplementedError("brick 03")
