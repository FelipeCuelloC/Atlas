"""Series derivadas (no se escriben en la tabla de observaciones)."""

from __future__ import annotations

from datetime import date


def _day(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def ipc_variations(index_rows) -> dict:
    """Variación mensual y a 12 meses (%) calculada desde `ipc_index`.

    Derivada, `exactness: "exact"` sobre el índice publicado. Solo se calcula cuando existe
    el mes inmediatamente anterior (o el mismo mes del año anterior); no se interpola."""
    index = {}
    for row in index_rows:
        if row.get("series", "ipc_index") != "ipc_index":
            continue
        day = _day(row["observed_on"])
        index[(day.year, day.month)] = float(row["value"])
    monthly, annual = [], []
    for (year, month), value in sorted(index.items()):
        stamp = (_last_day(year, month)).isoformat()
        prev = index.get((year, month - 1) if month > 1 else (year - 1, 12))
        if prev:
            monthly.append(_point(stamp, "ipc_monthly_derived", value / prev - 1))
        base = index.get((year - 1, month))
        if base:
            annual.append(_point(stamp, "ipc_annual_derived", value / base - 1))
    return {"monthly": monthly, "annual": annual}


def _last_day(year: int, month: int) -> date:
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1)


def _point(stamp: str, series: str, change: float) -> dict:
    return {
        "date": stamp,
        "series": series,
        "value": change * 100,
        "unit": "percent",
        "derived": True,
        "exactness": "exact",
    }


def policy_changes(rows) -> list[dict]:
    """Fechas en que cambia `policy_rate`: [{"date","from","to","bp"}] (bp = puntos básicos)."""
    points = sorted(
        (_day(r["observed_on"]), float(r["value"]))
        for r in rows
        if r.get("series", "policy_rate") == "policy_rate"
    )
    result = []
    for (_, before), (day, after) in zip(points, points[1:], strict=False):
        if after != before:
            result.append(
                {
                    "date": day.isoformat(),
                    "from": before,
                    "to": after,
                    "bp": round((after - before) * 100, 6),
                }
            )
    return result
