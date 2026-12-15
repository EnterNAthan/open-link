"""Caps, schedule and delays. Brick 01. Pure logic: no Playwright here."""

import random
import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings

from openprospect.core.contracts import Decision, MonthlyUsage, Usage
from openprospect.core.models import Account, ActionLog, Setting
from openprospect.core.registry import REGISTRY
from openprospect.limits import bounds

# LinkedIn resets the monthly search limit at midnight, Pacific time.
_LINKEDIN_TZ = ZoneInfo("America/Los_Angeles")

_HOUR = timedelta(hours=1)
_DAY_CAPS = {
    "profile_view": "profile_views_day",
    "search_page": "search_pages_day",
    "company_check": "company_checks_day",
    "invite": "invites_day",
}
# Every browser job records exactly one of these: they count the jobs of the last hour.
_HOURLY_ACTIONS = ("profile_view", "search_page")
_SEARCH_KINDS = ("search_page", "check_company", "visit_profile")
_HALVED_ON_WARNING = ("search_pages_day", "company_checks_day")
_TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d|24:00")


# --- Settings of the account, bounded again on every read ---


def _is_int(value: object, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _minutes(text: str) -> int:
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


def _valid_days(value: object) -> bool:
    return isinstance(value, list | tuple) and bool(value) and all(_is_int(d, 0, 6) for d in value)


def _valid_hours(value: object) -> bool:
    if not isinstance(value, list | tuple) or not value:
        return False
    for window in value:
        if not isinstance(window, list | tuple) or len(window) != 2:
            return False
        if not all(isinstance(t, str) and _TIME.fullmatch(t) for t in window):
            return False
    spans = sorted((_minutes(start), _minutes(end)) for start, end in value)
    if any(start >= end for start, end in spans):
        return False
    return all(a[1] <= b[0] for a, b in zip(spans, spans[1:], strict=False))


def _is_valid(key: str, value: object) -> bool:
    if key in bounds.CAPS:
        return _is_int(value, 1, bounds.CAPS[key].hard_max)
    if key in ("delay_min_seconds", "delay_max_seconds"):
        return _is_int(value, bounds.DELAY_MIN_SECONDS, bounds.DELAY_CEILING_SECONDS)
    if key == "days":
        return _valid_days(value)
    if key == "hours":
        return _valid_hours(value)
    return False


def _setting(account: Account, key: str, default):
    stored = account.limits if isinstance(account.limits, dict) else {}
    value = stored.get(key)
    return value if _is_valid(key, value) else default


def update_limits(account: Account, values: dict) -> None:
    """All or nothing. None removes a setting. ValueError messages are shown to the user."""
    for key, value in values.items():
        if value is not None and not _is_valid(key, value):
            raise ValueError(f"Réglage refusé, hors des bornes autorisées : {key} = {value!r}")
    merged = {**(account.limits if isinstance(account.limits, dict) else {}), **values}
    merged = {key: value for key, value in merged.items() if value is not None}
    low = merged.get("delay_min_seconds", bounds.DELAY_MIN_SECONDS)
    high = merged.get("delay_max_seconds", bounds.DELAY_MAX_SECONDS)
    if low > high:
        raise ValueError("Le délai minimal dépasse le délai maximal.")
    account.limits = merged
    account.save(update_fields=["limits"])


# --- Schedule ---


def _tz() -> ZoneInfo:
    return ZoneInfo(settings.TIME_ZONE)


def _at(day: date, minutes: int, tz: ZoneInfo) -> datetime:
    if minutes == 24 * 60:
        day, minutes = day + timedelta(days=1), 0
    return datetime.combine(day, time(minutes // 60, minutes % 60), tz).astimezone(UTC)


def _next_open(account: Account, moment: datetime) -> datetime:
    """moment itself if it is inside a window, else the start of the next one."""
    tz = _tz()
    days = _setting(account, "days", bounds.DEFAULT_DAYS)
    hours = sorted(_setting(account, "hours", bounds.DEFAULT_HOURS))
    local = moment.astimezone(tz)
    clock = local.hour * 60 + local.minute
    for offset in range(8):
        day = local.date() + timedelta(days=offset)
        if day.weekday() not in days:
            continue
        for start, end in hours:
            if offset == 0 and clock >= _minutes(end):
                continue
            if offset == 0 and clock >= _minutes(start):
                return moment
            return _at(day, _minutes(start), tz)
    raise AssertionError("A valid schedule opens at least once a week")


def _day_start(now: datetime) -> datetime:
    tz = _tz()
    return _at(now.astimezone(tz).date(), 0, tz)


# --- Month (LinkedIn search limit) ---


def next_monthly_reset(now: datetime) -> datetime:
    """The 1st at midnight, America/Los_Angeles."""
    local = now.astimezone(_LINKEDIN_TZ)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    return datetime(year, month, 1, tzinfo=_LINKEDIN_TZ).astimezone(UTC)


def _month_start(now: datetime) -> datetime:
    local = now.astimezone(_LINKEDIN_TZ)
    return datetime(local.year, local.month, 1, tzinfo=_LINKEDIN_TZ).astimezone(UTC)


def _warned(account: Account, now: datetime) -> bool:
    return bool(account.search_warning_at) and account.search_warning_at >= _month_start(now)


# --- Caps ---


def _caps(account: Account, now: datetime) -> dict[str, int]:
    caps = {name: _setting(account, name, cap.default) for name, cap in bounds.CAPS.items()}
    if account.warmup:
        # Calendar days since the connection. Never connected: first day.
        day = 0
        if account.connected_at:
            tz = _tz()
            day = (now.astimezone(tz).date() - account.connected_at.astimezone(tz).date()).days
        if day < len(bounds.WARMUP_INVITES):
            caps["invites_day"] = min(caps["invites_day"], bounds.WARMUP_INVITES[max(day, 0)])
    if account.reduced_until and account.reduced_until > now:
        caps = {name: max(1, value // 2) for name, value in caps.items()}
    if _warned(account, now):
        for name in _HALVED_ON_WARNING:
            caps[name] = max(1, caps[name] // 2)
    return caps


def _logged(account: Account, *actions: str):
    return ActionLog.objects.filter(account=account, action__in=actions)


def _window(account: Account, name: str, now: datetime):
    """The logged actions that count against the cap called name."""
    if name == "actions_hour":
        return _logged(account, *_HOURLY_ACTIONS).filter(at__gt=now - _HOUR)
    if name == "invites_week":
        return _logged(account, "invite").filter(at__gt=now - timedelta(days=7))
    action = next(action for action, cap in _DAY_CAPS.items() if cap == name)
    return _logged(account, action).filter(at__gte=_day_start(now))


def _frees_at(account: Account, name: str, cap: int, now: datetime) -> datetime | None:
    """None if there is room under the cap, else when there will be."""
    window = _window(account, name, now)
    used = window.count()
    if used < cap:
        return None
    if name in ("actions_hour", "invites_week"):
        oldest_to_expire = window.order_by("at").values_list("at", flat=True)[used - cap]
        return oldest_to_expire + (_HOUR if name == "actions_hour" else timedelta(days=7))
    tz = _tz()
    return _at(now.astimezone(tz).date() + timedelta(days=1), 0, tz)


def can_run(account: Account, kind: str, now: datetime) -> Decision:
    if kind == "login":  # the user is the one acting
        return Decision(True)
    if account.status != Account.Status.CONNECTED:
        return Decision(False, f"account_{account.status}")
    spec = REGISTRY[kind]
    if not spec.needs_browser:
        return Decision(True)

    # (reason, when it lifts), in the order of the brick plan.
    blockers: list[tuple[str, datetime]] = []
    opens = _next_open(account, now)
    if opens > now:
        blockers.append(("outside_hours", opens))
    caps = _caps(account, now)
    names = ["actions_hour"] if spec.actions else []
    if kind in _SEARCH_KINDS and account.search_paused_until and account.search_paused_until > now:
        names.append("search_paused")
    names += [_DAY_CAPS[action] for action in spec.actions]
    if "invite" in spec.actions:
        names.append("invites_week")
    for name in names:
        if name == "search_paused":
            blockers.append((name, account.search_paused_until))
        elif (free := _frees_at(account, name, caps[name], now)) is not None:
            blockers.append((name, free))

    if not blockers:
        return Decision(True)
    retry_at = _next_open(account, max(lifts for _, lifts in blockers))
    return Decision(False, blockers[0][0], retry_at)


def record(account: Account, action: str, now: datetime) -> None:
    """action is an ActionLog action, not a job kind."""
    if action not in ActionLog.Action.values:
        raise ValueError(f"Unknown action: {action}")
    ActionLog.objects.create(account=account, action=action, at=now)


def usage(account: Account, now: datetime) -> list[Usage]:
    caps = _caps(account, now)
    return [
        Usage(name, _window(account, name, now).count(), caps[name], cap.hard_max)
        for name, cap in bounds.CAPS.items()
    ]


def monthly_usage(account: Account, now: datetime) -> MonthlyUsage:
    since = _month_start(now)
    paused = account.search_paused_until
    return MonthlyUsage(
        searches=_logged(account, "search_page").filter(at__gte=since).count(),
        company_checks=_logged(account, "company_check").filter(at__gte=since).count(),
        warning_at=account.search_warning_at if _warned(account, now) else None,
        paused_until=paused if paused and paused > now else None,
        resets_at=next_monthly_reset(now),
    )


# --- Delays ---


def next_delay(account: Account, rng: random.Random) -> timedelta:
    """Call once per browser action. A long pause every 8 to 12 calls, kept across restarts."""
    counter, _ = Setting.objects.get_or_create(key=f"actions_before_pause:{account.pk}")
    every = bounds.PAUSE_EVERY_ACTIONS
    left = int(counter.value) if counter.value.isdigit() else rng.randint(*every)
    left -= 1
    if left <= 0:
        seconds = rng.uniform(*bounds.PAUSE_SECONDS)
        left = rng.randint(*every)
    else:
        low = _setting(account, "delay_min_seconds", bounds.DELAY_MIN_SECONDS)
        high = _setting(account, "delay_max_seconds", bounds.DELAY_MAX_SECONDS)
        seconds = rng.uniform(low, max(low, high))
    counter.value = str(left)
    counter.save(update_fields=["value"])
    return timedelta(seconds=seconds)
