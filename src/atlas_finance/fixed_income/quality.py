from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from atlas_finance.fixed_income import FixedIncomeError


@dataclass(frozen=True)
class Observation:
    series: str
    observed_on: date
    value: float
    unit: str = "percent"


SERIES = {
    "tes_cop_1y": ("tes", "percent", -10, 100, "daily_business"),
    "tes_cop_5y": ("tes", "percent", -10, 100, "daily_business"),
    "tes_cop_10y": ("tes", "percent", -10, 100, "daily_business"),
    "tes_uvr_1y": ("tes", "percent", -10, 100, "daily_business"),
    "tes_uvr_5y": ("tes", "percent", -10, 100, "daily_business"),
    "tes_uvr_10y": ("tes", "percent", -10, 100, "daily_business"),
    "policy_rate": ("policy", "percent", 0, 100, "daily_calendar"),
    "ipc_monthly": ("ipc", "percent", -100, 1000, "monthly"),
    "ipc_annual": ("ipc", "percent", -100, 10000, "monthly"),
    "ipc_index": ("ipc", "index_2018_100", 0, 1000000, "monthly"),
}


def validate(rows: list[Observation], source_id: str, cutoff: date) -> None:
    if not rows:
        raise FixedIncomeError("Sin observaciones: verificar formato y periodo de la fuente")
    seen = set()
    for row in rows:
        spec = SERIES.get(row.series)
        if spec is None or spec[0] != source_id:
            raise FixedIncomeError(f"Serie no autorizada para {source_id}: {row.series}")
        if row.unit != spec[1]:
            raise FixedIncomeError(f"Unidad incorrecta: {row.series}, se espera {spec[1]}")
        if not math.isfinite(row.value) or not spec[2] <= row.value <= spec[3]:
            raise FixedIncomeError(f"Valor fuera del rango de control: {row.series}")
        if row.series == "ipc_index" and row.value <= 0:
            raise FixedIncomeError("Índice IPC debe ser positivo")
        if row.observed_on > cutoff or row.observed_on < date(1900, 1, 1):
            raise FixedIncomeError(f"Fecha de dato inválida: {row.observed_on}")
        key = row.series, row.observed_on
        if key in seen:
            raise FixedIncomeError(f"Duplicado o conflicto en lote: {key}")
        seen.add(key)


def continuity(dates: list[date], frequency: str, calendar=None) -> dict:
    """Without `calendar` no holidays are inferred and weekday absences are candidates only.

    `calendar` is a predicate date -> is_business_day (see bizdays.legal_calendar). It is a
    legal-rule calendar, not the official session calendar, so residuals are reported in
    both directions: expected business days without data and data on rule holidays."""
    if not dates:
        return {"status": "empty", "missing_count": 0, "missing": []}
    present = set(dates)
    start, end = min(dates), max(dates)
    if frequency == "monthly":
        present_months = {(d.year, d.month) for d in present}
        expected = set()
        y, m = start.year, start.month
        while (y, m) <= (end.year, end.month):
            expected.add((y, m))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        missing = [f"{y:04}-{m:02}" for y, m in sorted(expected - present_months)]
        status = "gaps" if missing else "complete_within_observed_range"
    else:
        expected = {start + timedelta(days=n) for n in range((end - start).days + 1)}
        if frequency == "daily_business":
            expected = {d for d in expected if d.weekday() < 5}
            if calendar is not None:
                expected = {d for d in expected if calendar(d)}
                unexpected = sorted(d.isoformat() for d in present - expected)
                missing = [d.isoformat() for d in sorted(expected - present)]
                return {
                    "status": "legal_holiday_rule",
                    "missing_count": len(missing),
                    "missing": missing[:30],
                    "present_on_holiday_count": len(unexpected),
                    "present_on_holiday": unexpected[:30],
                }
        missing = [d.isoformat() for d in sorted(expected - present)]
        status = (
            "calendar_unverified"
            if frequency == "daily_business"
            else "gaps"
            if missing
            else "complete_within_observed_range"
        )
    return {"status": status, "missing_count": len(missing), "missing": missing[:30]}
