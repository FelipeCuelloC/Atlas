"""Market conventions for the TES analytics, loaded from ``config/tes_conventions.json``."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.runtime import config_root

COMPOUNDINGS = ("effective_annual", "continuous")


@dataclass(frozen=True)
class Conventions:
    zero_compounding: str
    policy_rate_convention: str
    coupon_frequency: int
    day_count: str
    yield_convention: str
    ns_tau_years: float
    ns_tau_grid_years: tuple[float, ...]
    stale_business_days: int
    verified: bool


def load_conventions(path: Path | None = None) -> Conventions:
    target = path or config_root() / "tes_conventions.json"
    try:
        raw = json.loads(Path(target).read_text(encoding="utf-8"))
        if raw["schema_version"] != 1:
            raise ValueError("schema_version no compatible")
        result = Conventions(
            zero_compounding=str(raw["zero_compounding"]),
            policy_rate_convention=str(raw["policy_rate_convention"]),
            coupon_frequency=int(raw["coupon_frequency"]),
            day_count=str(raw["day_count"]),
            yield_convention=str(raw["yield_convention"]),
            ns_tau_years=float(raw["ns_tau_years"]),
            ns_tau_grid_years=tuple(float(v) for v in raw["ns_tau_grid_years"]),
            stale_business_days=int(raw["stale_business_days"]),
            verified=bool(raw["verified"]),
        )
        if result.zero_compounding not in COMPOUNDINGS:
            raise ValueError(f"composicion no soportada: {result.zero_compounding}")
        if result.coupon_frequency < 1 or result.ns_tau_years <= 0:
            raise ValueError("frecuencia o tau invalidos")
        return result
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FixedIncomeError(f"Convenciones TES invalidas: {exc}") from exc


def _check(compounding: str) -> None:
    if compounding not in COMPOUNDINGS:
        raise ValueError(f"composicion no soportada: {compounding}")


def discount_factor(rate: float, years: float, compounding: str = "effective_annual") -> float:
    """Discount factor for a zero ``rate`` (decimal) over ``years``."""
    _check(compounding)
    if compounding == "continuous":
        return math.exp(-rate * years)
    return (1.0 + rate) ** (-years)


def rate_from_discount_factor(
    df: float, years: float, compounding: str = "effective_annual"
) -> float:
    """Inverse of :func:`discount_factor`."""
    _check(compounding)
    if df <= 0 or years <= 0:
        raise ValueError("factor de descuento o plazo no positivo")
    if compounding == "continuous":
        return -math.log(df) / years
    return df ** (-1.0 / years) - 1.0
