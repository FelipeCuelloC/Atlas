"""Calendario legal colombiano por regla (Ley 51 de 1983 / Ley Emiliani).

Es un calendario legal por regla, no el calendario oficial de sesiones del mercado:
los cierres de mercado que no son festivos legales van en config/co_market_closures.json.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.runtime import config_root

LABEL = "calendario legal por regla (Ley 51 de 1983), no calendario oficial de sesiones"
FIXED = ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25))
MOVED = ((1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11))


def easter(year: int) -> date:
    """Domingo de Pascua gregoriano (algoritmo anónimo de Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month, day = divmod(h + ell - 7 * m + 114, 31)
    return date(year, month, day + 1)


def next_monday(d: date) -> date:
    """Lunes siguiente; si ya es lunes se queda (traslado de la Ley 51)."""
    return d + timedelta(days=(7 - d.weekday()) % 7)


@lru_cache(maxsize=64)
def holidays(year: int) -> frozenset[date]:
    pascua = easter(year)
    result = {date(year, m, d) for m, d in FIXED}
    result |= {next_monday(date(year, m, d)) for m, d in MOVED}
    result |= {pascua - timedelta(days=3), pascua - timedelta(days=2)}
    result |= {next_monday(pascua + timedelta(days=n)) for n in (39, 60, 68)}
    return frozenset(result)


def load_closures(path: Path | None = None) -> frozenset[date]:
    """Cierres de mercado explícitos que no son festivos legales."""
    try:
        payload = json.loads(
            (path or config_root() / "co_market_closures.json").read_text(encoding="utf-8")
        )
        if payload["schema_version"] != 1:
            raise ValueError("versión no compatible")
        return frozenset(date.fromisoformat(c["date"]) for c in payload["closures"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FixedIncomeError(
            f"Cierres de mercado inválidos; revisar configuración: {exc}"
        ) from exc


def is_business_day(d: date, closures: Iterable[date] | None = None) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year) and d not in (closures or ())


def business_days_between(a: date, b: date, closures: Iterable[date] | None = None) -> int:
    """Días hábiles estrictamente posteriores a `a` hasta `b` inclusive (negativo si b < a)."""
    if b < a:
        return -business_days_between(b, a, closures)
    closed = frozenset(closures or ())
    return sum(is_business_day(a + timedelta(days=n), closed) for n in range(1, (b - a).days + 1))


def add_business_days(d: date, n: int, closures: Iterable[date] | None = None) -> date:
    closed = frozenset(closures or ())
    step = 1 if n >= 0 else -1
    left = abs(n)
    while left:
        d += timedelta(days=step)
        if is_business_day(d, closed):
            left -= 1
    return d


def legal_calendar(closures: Iterable[date] | None = None) -> Callable[[date], bool]:
    """Predicado `es hábil` para `quality.continuity(..., calendar=...)`."""
    closed = frozenset(closures or ())
    return lambda d: is_business_day(d, closed)
