"""Brick 06."""

from openprospect.core.contracts import Browser, NewJob
from openprospect.core.models import Job


def send_invite(job: Job, browser: Browser | None) -> list[NewJob]:
    raise NotImplementedError("brick 06")


def check_acceptances(job: Job, browser: Browser | None) -> list[NewJob]:
    raise NotImplementedError("brick 06")
