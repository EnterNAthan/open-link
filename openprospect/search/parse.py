"""Brick 03."""

from playwright.sync_api import Page

from openprospect.core.contracts import SearchCard


def parse_search(page: Page) -> list[SearchCard]:
    raise NotImplementedError("brick 03")
