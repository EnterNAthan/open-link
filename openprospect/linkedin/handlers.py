"""Brick 02."""

from openprospect.core.contracts import Browser, NewJob
from openprospect.core.models import Job


def login(job: Job, browser: Browser | None) -> list[NewJob]:
    raise NotImplementedError("brick 02")


def visit_profile(job: Job, browser: Browser | None) -> list[NewJob]:
    raise NotImplementedError("brick 02")
