"""Brick 02."""

from playwright.sync_api import Page

from openprospect.core.contracts import ProfileData


def parse_profile(page: Page) -> ProfileData:
    raise NotImplementedError("brick 02")
