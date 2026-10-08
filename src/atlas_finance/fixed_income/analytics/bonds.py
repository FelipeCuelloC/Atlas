"""Generic fixed-coupon bullet bond per 100 of face. Coupon and yield are decimals.

Cash-flow times are measured back from maturity in steps of 1/frequency, so the first coupon
falls at ``t1`` in (0, 1/frequency]. Accrued interest is linear in the fraction of the current
coupon period elapsed. Yields use effective-annual compounding: DF = (1 + y) ** -t.
"""

from __future__ import annotations

from collections.abc import Callable

from scipy.optimize import brentq

from atlas_finance.fixed_income.analytics.conventions import discount_factor

FACE = 100.0
_EPS = 1e-9


def cashflows(
    coupon: float, maturity_years: float, frequency: int = 1
) -> list[tuple[float, float]]:
    """(t, cash flow per 100) in ascending t; the last flow includes the redemption."""
    if maturity_years <= 0 or frequency < 1:
        raise ValueError("vencimiento o frecuencia invalidos")
    count = int((maturity_years * frequency) // 1 + 1)
    times = [
        round(maturity_years - k / frequency, 12)
        for k in range(count)
        if maturity_years - k / frequency > _EPS
    ]
    times.sort()
    coupon_amount = FACE * coupon / frequency
    flows = [(t, coupon_amount) for t in times]
    flows[-1] = (flows[-1][0], flows[-1][1] + FACE)
    return flows


def _accrued(coupon: float, flows: list[tuple[float, float]], frequency: int) -> float:
    elapsed = 1.0 - flows[0][0] * frequency
    elapsed = min(max(elapsed, 0.0), 1.0)
    if elapsed < 1e-9 or elapsed > 1.0 - 1e-9:
        return 0.0
    return FACE * coupon / frequency * elapsed


def _result(dirty: float, accrued: float) -> dict:
    return {"dirty": dirty, "clean": dirty - accrued, "accrued": accrued}


def price_from_yield(coupon, maturity_years, yield_rate, frequency: int = 1) -> dict:
    flows = cashflows(coupon, maturity_years, frequency)
    dirty = sum(cf * (1.0 + yield_rate) ** (-t) for t, cf in flows)
    return _result(dirty, _accrued(coupon, flows, frequency))


def yield_from_price(coupon, maturity_years, clean_price, frequency: int = 1) -> float:
    """Effective-annual yield matching ``clean_price`` (brentq on [-50%, 500%])."""

    def gap(rate: float) -> float:
        return price_from_yield(coupon, maturity_years, rate, frequency)["clean"] - clean_price

    low, high = -0.5, 5.0
    if gap(low) * gap(high) > 0:
        raise ValueError("precio fuera del rango resoluble")
    return float(brentq(gap, low, high, xtol=1e-14, rtol=1e-13))


def price_from_curve(
    coupon,
    maturity_years,
    zero_fn: Callable[[float], float],
    frequency: int = 1,
    *,
    compounding: str = "effective_annual",
    min_tenor: float = 1.0,
    max_tenor: float = 10.0,
) -> dict:
    """Price discounting every flow at the zero rate for its own time.

    Flows earlier than ``min_tenor`` (1 year, the shortest curve node) are discounted at the
    1-year zero rate held flat: the curve is not extrapolated below its first node, so short
    flows are an approximation. A flow beyond ``max_tenor`` (10 years) raises ValueError.
    """
    flows = cashflows(coupon, maturity_years, frequency)
    if flows[-1][0] > max_tenor + 1e-9:
        raise ValueError(f"flujo a {flows[-1][0]} anos supera el ultimo nodo ({max_tenor})")
    dirty = 0.0
    for t, cf in flows:
        rate = zero_fn(max(t, min_tenor))
        dirty += cf * discount_factor(rate, t, compounding)
    return _result(dirty, _accrued(coupon, flows, frequency))


def risk(coupon, maturity_years, yield_rate, frequency: int = 1) -> dict:
    """Macaulay and modified duration (years), convexity, DV01 per 100 face and 1 bp.

    ``modified = macaulay / (1 + y)`` (effective annual). ``convexity`` is
    sum(t (t+1) CF (1+y)^-(t+2)) / dirty. ``dv01`` is the analytic value and ``dv01_bump`` the
    central +/-1 bp repricing.
    """
    flows = cashflows(coupon, maturity_years, frequency)
    base = 1.0 + yield_rate
    dirty = sum(cf * base ** (-t) for t, cf in flows)
    macaulay = sum(t * cf * base ** (-t) for t, cf in flows) / dirty
    convexity = sum(t * (t + 1.0) * cf * base ** (-(t + 2.0)) for t, cf in flows) / dirty
    modified = macaulay / base
    up = price_from_yield(coupon, maturity_years, yield_rate + 1e-4, frequency)["dirty"]
    down = price_from_yield(coupon, maturity_years, yield_rate - 1e-4, frequency)["dirty"]
    return {
        "macaulay": macaulay,
        "modified": modified,
        "convexity": convexity,
        "dv01": modified * dirty / 10000.0,
        "dv01_bump": (down - up) / 2.0,
    }
