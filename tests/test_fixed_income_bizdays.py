"""Calendario legal por regla (Ley 51 de 1983). Listas verificadas contra ausencias del TES."""

from datetime import date, timedelta

from atlas_finance.fixed_income import bizdays
from atlas_finance.fixed_income.quality import continuity

HOLIDAYS_2024 = [
    "2024-01-01", "2024-01-08", "2024-03-25", "2024-03-28", "2024-03-29", "2024-05-01",
    "2024-05-13", "2024-06-03", "2024-06-10", "2024-07-01", "2024-07-20", "2024-08-07",
    "2024-08-19", "2024-10-14", "2024-11-04", "2024-11-11", "2024-12-08", "2024-12-25",
]  # fmt: skip
# 2025: 30-jun es a la vez Sagrado Corazón y San Pedro y San Pablo (17 fechas distintas).
HOLIDAYS_2025 = [
    "2025-01-01", "2025-01-06", "2025-03-24", "2025-04-17", "2025-04-18", "2025-05-01",
    "2025-06-02", "2025-06-23", "2025-06-30", "2025-07-20", "2025-08-07", "2025-08-18",
    "2025-10-13", "2025-11-03", "2025-11-17", "2025-12-08", "2025-12-25",
]  # fmt: skip


def test_easter_known_dates():
    assert bizdays.easter(2024) == date(2024, 3, 31)
    assert bizdays.easter(2025) == date(2025, 4, 20)
    assert bizdays.easter(2026) == date(2026, 4, 5)
    assert bizdays.easter(2003) == date(2003, 4, 20)


def test_holidays_2024_and_2025_match_hand_checked_lists():
    assert sorted(d.isoformat() for d in bizdays.holidays(2024)) == HOLIDAYS_2024
    assert sorted(d.isoformat() for d in bizdays.holidays(2025)) == HOLIDAYS_2025


def test_moved_holidays_land_on_monday_and_fixed_ones_do_not_move():
    for year in range(2003, 2027):
        days = bizdays.holidays(year)
        for month, day in bizdays.FIXED:
            assert date(year, month, day) in days
        for month, day in bizdays.MOVED:
            moved = bizdays.next_monday(date(year, month, day))
            assert moved.weekday() == 0 and moved in days


def test_business_day_arithmetic():
    assert not bizdays.is_business_day(date(2024, 3, 28))
    assert bizdays.is_business_day(date(2024, 3, 27))
    # Cuentan 26, 27 y 1-abr; no cuentan lun 25 (San José movido) ni jue 28 / vie 29 (Semana Santa).
    assert bizdays.business_days_between(date(2024, 3, 22), date(2024, 4, 1)) == 3
    assert bizdays.business_days_between(date(2024, 4, 1), date(2024, 3, 22)) == -3
    assert bizdays.business_days_between(date(2024, 3, 22), date(2024, 3, 22)) == 0
    assert bizdays.add_business_days(date(2024, 3, 22), 3) == date(2024, 4, 1)
    assert bizdays.add_business_days(date(2024, 4, 1), -3) == date(2024, 3, 22)
    closed = {date(2024, 12, 31)}
    assert not bizdays.is_business_day(date(2024, 12, 31), closed)
    assert bizdays.add_business_days(date(2024, 12, 30), 1, closed) == date(2025, 1, 2)


def test_closures_file_lists_last_business_day_of_each_year():
    closures = bizdays.load_closures()
    assert date(2024, 12, 31) in closures and date(2023, 12, 29) in closures
    assert len(closures) == 23
    assert all(not bizdays.is_business_day(d, closures) for d in closures)
    assert all(bizdays.is_business_day(d) for d in closures)


def test_continuity_with_calendar_reports_rule_and_residuals_both_ways():
    year = [date(2025, 1, 1) + timedelta(days=n) for n in range(365)]
    business = [d for d in year if bizdays.is_business_day(d)]
    calendar = bizdays.legal_calendar()
    clean = continuity(business, "daily_business", calendar)
    assert clean["status"] == "legal_holiday_rule"
    assert (clean["missing_count"], clean["present_on_holiday_count"]) == (0, 0)
    dates = [d for d in business if d != date(2025, 3, 5)] + [date(2025, 4, 18)]
    result = continuity(dates, "daily_business", calendar)
    assert result["missing"] == ["2025-03-05"]
    assert result["present_on_holiday"] == ["2025-04-18"]
    # Sin calendario el comportamiento anterior no cambia.
    assert continuity(business, "daily_business")["status"] == "calendar_unverified"
    assert continuity(business, "daily_calendar")["status"] == "gaps"
    assert bizdays.LABEL.endswith("no calendario oficial de sesiones")
