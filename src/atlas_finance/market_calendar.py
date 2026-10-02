"""Offline US cash-equity calendar; unsupported coverage fails closed."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

CALENDAR_VERSION = "nyse_cash_equities_2026_v1"
CALENDAR_SOURCE = "https://www.nyse.com/trade/hours-calendars"
HOLIDAYS = frozenset(
    date.fromisoformat(value)
    for value in (
        "2026-01-01",
        "2026-01-19",
        "2026-02-16",
        "2026-04-03",
        "2026-05-25",
        "2026-06-19",
        "2026-07-03",
        "2026-09-07",
        "2026-11-26",
        "2026-12-25",
    )
)
EARLY_CLOSES = frozenset((date(2026, 11, 27), date(2026, 12, 24)))


class MarketCalendarError(ValueError):
    """A calendar range or observation time cannot be verified."""


def due_market_dates(*, after: date, as_of: date, now: datetime) -> list[date]:
    if now.tzinfo is None:
        raise MarketCalendarError("calendar requires a timezone-aware observation time")
    if after.year != 2026 or as_of.year != 2026:
        raise MarketCalendarError(
            "calendar coverage is limited to 2026; update the versioned calendar"
        )
    if as_of > now.astimezone(UTC).date():
        raise MarketCalendarError("future calendar cuts are forbidden")
    result = []
    current = after + timedelta(days=1)
    while current <= as_of:
        if current.weekday() < 5 and current not in HOLIDAYS:
            # US DST boundaries for the explicitly supported year, no system tzdata dependency.
            dst = date(2026, 3, 8) <= current < date(2026, 11, 1)
            close_utc_hour = (13 if current in EARLY_CLOSES else 16) + (4 if dst else 5)
            close = datetime(current.year, current.month, current.day, close_utc_hour, tzinfo=UTC)
            if close <= now.astimezone(UTC):
                result.append(current)
        current += timedelta(days=1)
    return result
