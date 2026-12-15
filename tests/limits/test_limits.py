import random
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from openprospect.core.models import ActionLog
from openprospect.limits.api import (
    can_run,
    monthly_usage,
    next_delay,
    next_monthly_reset,
    record,
    update_limits,
    usage,
)

PARIS = ZoneInfo("Europe/Paris")
PACIFIC = ZoneInfo("America/Los_Angeles")


def paris(month, day, hour=10, minute=0, year=2027):
    return datetime(year, month, day, hour, minute, tzinfo=PARIS)


# Monday 11 January 2027, inside the morning window.
NOW = paris(1, 11)


@pytest.fixture
def account(make_account):
    return make_account(warmup=False)


def log(account, action, at, count=1):
    ActionLog.objects.bulk_create(
        [ActionLog(account=account, action=action, at=at) for _ in range(count)]
    )


def limit(account, name, now=NOW):
    return next(u.limit for u in usage(account, now) if u.name == name)


def test_26th_invitation_of_the_day_is_refused(account):
    log(account, "invite", NOW - timedelta(minutes=30), 24)
    assert can_run(account, "send_invite", NOW).allowed
    record(account, "invite", NOW)
    decision = can_run(account, "send_invite", NOW)
    assert (decision.reason, decision.retry_at) == ("invites_day", paris(1, 12, 9))


def test_101st_invitation_over_7_days_is_refused(account):
    # 25 a day from Tuesday 5 to Friday 8.
    for day in (5, 6, 7, 8):
        log(account, "invite", paris(1, day, 11), 25)
    decision = can_run(account, "send_invite", NOW)
    assert (decision.reason, decision.retry_at) == ("invites_week", paris(1, 12, 11))


def test_retry_is_the_latest_of_all_blocking_caps(account):
    for day in (7, 8, 9):
        log(account, "invite", paris(1, day, 11), 25)
    log(account, "invite", NOW - timedelta(hours=2), 25)
    decision = can_run(account, "send_invite", NOW)
    assert (decision.reason, decision.retry_at) == ("invites_day", paris(1, 14, 11))


def test_invite_needs_room_in_views_too(account):
    log(account, "profile_view", NOW - timedelta(hours=2), 80)
    assert can_run(account, "send_invite", NOW).reason == "profile_views_day"


def test_hourly_cap_counts_one_action_per_job(account):
    at = NOW - timedelta(minutes=40)
    log(account, "profile_view", at, 11)
    log(account, "company_check", at, 11)
    log(account, "invite", at, 11)
    assert can_run(account, "visit_profile", NOW).allowed
    log(account, "search_page", at)
    decision = can_run(account, "visit_profile", NOW)
    assert (decision.reason, decision.retry_at) == ("actions_hour", at + timedelta(hours=1))


@pytest.mark.parametrize(
    ("moment", "retry"),
    [
        (paris(1, 11, 12, 30), paris(1, 11, 14)),
        (paris(1, 16, 10), paris(1, 18, 9)),  # Saturday
        (paris(1, 11, 18, 1), paris(1, 12, 9)),
        (paris(1, 11, 8, 59), paris(1, 11, 9)),
    ],
)
def test_outside_hours(account, moment, retry):
    decision = can_run(account, "visit_profile", moment)
    assert (decision.reason, decision.retry_at) == ("outside_hours", retry)


@pytest.mark.parametrize(("month", "day", "utc_hour"), [(3, 29, 7), (11, 1, 8)])
def test_daylight_saving_changes(account, month, day, utc_hour):
    # The Monday after each change: 9 h in Paris moves in UTC.
    opening = datetime(2027, month, day, utc_hour, tzinfo=UTC)
    friday_evening = paris(month, day, 19) - timedelta(days=3)
    assert can_run(account, "visit_profile", friday_evening).retry_at == opening
    assert not can_run(account, "visit_profile", opening - timedelta(minutes=1)).allowed
    assert can_run(account, "visit_profile", opening).allowed


def test_login_and_qualify_exceptions(make_account):
    blocked = make_account(status="blocked")
    night = paris(1, 16, 3)
    assert can_run(blocked, "login", night).allowed
    assert not can_run(blocked, "qualify", night).allowed
    assert can_run(make_account(), "qualify", night).allowed


@pytest.mark.parametrize("status", ["disconnected", "paused", "blocked"])
def test_only_a_connected_account_runs(make_account, status):
    assert can_run(make_account(status=status), "visit_profile", NOW).reason == f"account_{status}"


def test_warmup_counts_days_since_connection(make_account):
    account = make_account(connected_at=NOW)
    caps = [limit(account, "invites_day", NOW + timedelta(days=day)) for day in range(8)]
    assert caps == [5, 8, 10, 13, 16, 19, 22, 25]
    assert limit(make_account(connected_at=None), "invites_day") == 5


def test_limits_are_halved_after_a_block(account):
    account.reduced_until = NOW + timedelta(days=1)
    assert [u.limit for u in usage(account, NOW)] == [12, 50, 40, 5, 10, 6]
    update_limits(account, {"actions_hour": 1})
    assert limit(account, "actions_hour") == 1


@pytest.mark.parametrize(
    "values",
    [
        {"invites_day": 26},
        {"invites_week": 101},
        {"profile_views_day": 81},
        {"search_pages_day": 21},
        {"company_checks_day": 41},
        {"actions_hour": 21},
        {"invites_day": 0},
        {"invites_day": True},
        {"delay_min_seconds": 44},
        {"delay_max_seconds": 3601},
        {"delay_min_seconds": 200},
        {"days": []},
        {"days": [7]},
        {"hours": [["12:00", "09:00"]]},
        {"hours": [["09:00", "12:00"], ["11:00", "13:00"]]},
        {"unknown": 1},
    ],
)
def test_out_of_bounds_values_are_refused(account, values):
    with pytest.raises(ValueError):
        update_limits(account, {"search_pages_day": 15, **values})
    account.refresh_from_db()
    assert account.limits == {}


def test_out_of_bounds_values_are_ignored_on_read(account):
    account.limits = {
        "invites_day": 500,
        "actions_hour": "20",
        "delay_min_seconds": 1,
        "delay_max_seconds": 2,
        "hours": "always",
    }
    assert limit(account, "invites_day") == 25
    assert limit(account, "actions_hour") == 12
    assert not can_run(account, "visit_profile", paris(1, 11, 23)).allowed
    assert next_delay(account, random.Random(1)) >= timedelta(seconds=45)


def test_explicit_schedule(account):
    update_limits(account, {"days": [5], "hours": [["00:00", "24:00"]]})
    assert can_run(account, "visit_profile", paris(1, 16, 23, 59)).allowed
    assert can_run(account, "visit_profile", NOW).retry_at == paris(1, 16, 0)


def test_delays_with_a_long_pause_every_8_to_12_actions(account):
    rng = random.Random(3)
    delays = [next_delay(account, rng).total_seconds() for _ in range(200)]
    pauses = [index for index, seconds in enumerate(delays) if seconds > 180]
    assert all(600 <= delays[index] <= 1800 for index in pauses)
    assert all(45 <= seconds <= 180 for seconds in delays if seconds <= 180)
    assert all(8 <= b - a <= 12 for a, b in zip(pauses, pauses[1:], strict=False))
    assert 7 <= pauses[0] <= 11


@pytest.mark.parametrize(
    ("now", "reset"),
    [
        (datetime(2026, 12, 20, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=PACIFIC)),
        # Already January in Paris, still December in California.
        (paris(1, 1, 8), datetime(2027, 1, 1, tzinfo=PACIFIC)),
        (datetime(2027, 3, 31, tzinfo=UTC), datetime(2027, 4, 1, tzinfo=PACIFIC)),
    ],
)
def test_next_monthly_reset(now, reset):
    assert next_monthly_reset(now) == reset


def test_monthly_pause_stops_searches_only(account):
    now = paris(12, 15, year=2026)
    account.search_paused_until = next_monthly_reset(now)
    for kind in ("search_page", "check_company", "visit_profile"):
        decision = can_run(account, kind, now)
        # 1 January 00:00 Pacific is 09:00 in Paris, a Friday.
        assert (decision.reason, decision.retry_at) == ("search_paused", paris(1, 1, 9))
    for kind in ("send_invite", "check_acceptances", "qualify"):
        assert can_run(account, kind, now).allowed
    assert can_run(account, "search_page", paris(1, 1, 9)).allowed


def test_warning_halves_search_caps_until_the_reset(account):
    account.search_warning_at = NOW
    assert limit(account, "search_pages_day") == 5
    assert limit(account, "company_checks_day") == 10
    assert limit(account, "invites_day") == 25
    assert limit(account, "profile_views_day") == 80
    assert limit(account, "search_pages_day", paris(2, 2)) == 10


def test_monthly_usage_counts_since_the_reset(account):
    log(account, "search_page", datetime(2026, 12, 31, 12, tzinfo=PACIFIC), 3)
    log(account, "search_page", NOW, 2)
    log(account, "company_check", NOW)
    month = monthly_usage(account, NOW)
    assert (month.searches, month.company_checks) == (2, 1)
    assert month.resets_at == datetime(2027, 2, 1, tzinfo=PACIFIC)
    assert month.warning_at is None and month.paused_until is None


def test_record_refuses_a_job_kind(account):
    with pytest.raises(ValueError):
        record(account, "visit_profile", NOW)
