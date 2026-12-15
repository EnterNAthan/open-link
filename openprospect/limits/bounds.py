"""Defaults and hard bounds of docs/SAFETY-LIMITS.md. Never raise them without Nathan."""

from typing import NamedTuple


class Cap(NamedTuple):
    default: int
    hard_max: int


# Keys are both the keys of Account.limits and the names returned by usage().
CAPS: dict[str, Cap] = {
    "invites_day": Cap(25, 25),
    "invites_week": Cap(100, 100),
    "profile_views_day": Cap(80, 80),
    "search_pages_day": Cap(10, 20),
    "company_checks_day": Cap(20, 40),
    "actions_hour": Cap(12, 20),
}

# Invitations per day during the first 7 days after the connection.
WARMUP_INVITES: tuple[int, ...] = (5, 8, 10, 13, 16, 19, 22)

# Delay between two actions, in seconds. The default minimum is also the floor.
DELAY_MIN_SECONDS = 45
DELAY_MAX_SECONDS = 180
DELAY_CEILING_SECONDS = 3600

# Long pause, not adjustable.
PAUSE_EVERY_ACTIONS = (8, 12)
PAUSE_SECONDS = (10 * 60, 30 * 60)

# Schedule: Monday is 0. Outside these days and hours only by explicit setting.
DEFAULT_DAYS: tuple[int, ...] = (0, 1, 2, 3, 4)
DEFAULT_HOURS: tuple[tuple[str, str], ...] = (("09:00", "12:00"), ("14:00", "18:00"))
