"""Brick 04."""

from openprospect.core.contracts import Browser, NewJob
from openprospect.core.models import Job


def qualify(job: Job, browser: Browser | None) -> list[NewJob]:
    raise NotImplementedError("brick 04")
