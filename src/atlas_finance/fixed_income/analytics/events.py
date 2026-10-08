"""Calendar events and an event study around policy-rate changes.

The event study is a changes-only sample: only dates on which the daily policy-rate series
moved are used, dated by the *effective* date at which the new rate first appears in the
series (not the announcement date). Moves anticipated before that date are therefore not
captured, and clustered hiking/cutting cycles produce overlapping windows (hence the
Newey-West t-statistic from ``lab.estimators.mean_t_stat``).

Window arithmetic uses row offsets in the panel's own trading-date index: for a change on
date ``d`` the base row is the last trading row strictly before ``d`` and the window ``h``
change is ``level[base + h] - level[base]``.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence

import numpy as np

from atlas_finance.lab.estimators import mean_t_stat

WINDOWS = (1, 5, 21)
STUDY_SERIES = ("tes_cop_1y", "tes_cop_5y", "tes_cop_10y", "slope_10_1")
_MIN_MOVE_PCT = 1e-9


def policy_change_dates(policy: Sequence[tuple[str, float]]) -> list[dict]:
    """Dates where the policy rate (percent) differs from the previous observation."""
    out = []
    previous = None
    for day, value in sorted(policy):
        if previous is not None and abs(value - previous) > _MIN_MOVE_PCT:
            out.append(
                {
                    "date": day,
                    "change_bp": (value - previous) * 100.0,
                    "direction": "hike" if value > previous else "cut",
                }
            )
        previous = value
    return out


def _clean(value: float):
    return None if value is None or not np.isfinite(value) else float(value)


def event_study(
    dates: Sequence[str],
    levels_bp: dict[str, np.ndarray],
    changes: Sequence[dict],
    windows: Sequence[int] = WINDOWS,
) -> dict:
    """Mean yield change (bp) h trading days after each policy change, by direction."""
    index = list(dates)
    samples: dict[tuple[int, str, str], list[float]] = {}
    for change in changes:
        base = bisect_left(index, change["date"]) - 1
        if base < 0:
            continue
        for h in windows:
            if base + h >= len(index):
                continue
            for name, level in levels_bp.items():
                delta = level[base + h] - level[base]
                if np.isfinite(delta):
                    for direction in (change["direction"], "all"):
                        samples.setdefault((h, name, direction), []).append(float(delta))
    rows = []
    for h in windows:
        for name in levels_bp:
            for direction in ("hike", "cut", "all"):
                values = np.array(samples.get((h, name, direction), []), dtype=float)
                t_stat = mean_t_stat(values)[1] if values.size else float("nan")
                mean = float(values.mean()) if values.size else float("nan")
                rows.append(
                    {
                        "window_days": h,
                        "series": name,
                        "direction": direction,
                        "mean_bp": _clean(mean),
                        "t_stat": _clean(t_stat),
                        "n": int(values.size),
                    }
                )
    return {
        "n": len(changes),
        "n_hikes": sum(1 for c in changes if c["direction"] == "hike"),
        "n_cuts": sum(1 for c in changes if c["direction"] == "cut"),
        "first_change": changes[0]["date"] if changes else None,
        "last_change": changes[-1]["date"] if changes else None,
        "windows": rows,
        "note": (
            "Muestra solo de cambios, con fechas efectivas de la serie diaria de tasa de "
            "politica; no incluye reuniones sin cambio ni mide el anuncio previo."
        ),
    }


def upcoming_events(events: Sequence[dict], as_of: str, limit: int = 20) -> list[dict]:
    """Scheduled events strictly after ``as_of`` (ISO date), earliest first."""
    out = []
    for event in events:
        day = event.get("event_date") or event.get("date")
        if not day or day <= as_of or event.get("status") == "not_in_latest_calendar":
            continue
        out.append(
            {
                "date": day,
                "kind": event.get("kind"),
                "label": event.get("title") or event.get("label") or event.get("event_id"),
                "status": event.get("status"),
                "source_id": event.get("source_id"),
            }
        )
    out.sort(key=lambda e: (e["date"], str(e["label"])))
    return out[:limit]
