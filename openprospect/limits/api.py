"""Caps, schedule and delays. Brick 01. Pure logic: no Playwright here."""

import random
from datetime import datetime, timedelta

from openprospect.core.contracts import Decision, MonthlyUsage, Usage
from openprospect.core.models import Account


def can_run(account: Account, kind: str, now: datetime) -> Decision:
    raise NotImplementedError("brick 01")


def record(account: Account, action: str, now: datetime) -> None:
    """action is an ActionLog action, not a job kind."""
    raise NotImplementedError("brick 01")


def next_delay(account: Account, rng: random.Random) -> timedelta:
    raise NotImplementedError("brick 01")


def usage(account: Account, now: datetime) -> list[Usage]:
    """Fake values until brick 01, so that the interface can be built."""
    return [
        Usage("invites_day", 7, 25, 25),
        Usage("invites_week", 41, 100, 100),
        Usage("profile_views_day", 33, 80, 80),
        Usage("search_pages_day", 4, 10, 20),
        Usage("company_checks_day", 3, 20, 40),
        Usage("actions_hour", 6, 12, 20),
    ]


def monthly_usage(account: Account, now: datetime) -> MonthlyUsage:
    """Fake values until brick 01."""
    return MonthlyUsage(
        searches=42,
        company_checks=11,
        warning_at=None,
        paused_until=None,
        resets_at=now + timedelta(days=12),
    )


def next_monthly_reset(now: datetime) -> datetime:
    """The 1st at midnight, America/Los_Angeles."""
    raise NotImplementedError("brick 01")


def update_limits(account: Account, values: dict) -> None:
    raise NotImplementedError("brick 01")
