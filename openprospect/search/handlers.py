"""Brick 03."""

from openprospect.core.contracts import Browser, NewJob
from openprospect.core.models import Job


def search_page(job: Job, browser: Browser | None) -> list[NewJob]:
    raise NotImplementedError("brick 03")


def check_company(job: Job, browser: Browser | None) -> list[NewJob]:
    raise NotImplementedError("brick 03")
