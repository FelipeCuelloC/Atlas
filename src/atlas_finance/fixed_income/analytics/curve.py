"""Zero-coupon curve helpers. Rates are decimals, tenors in years."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

import numpy as np

from atlas_finance.fixed_income.analytics.conventions import discount_factor


def forward_rate(rate_a, years_a, rate_b, years_b, compounding: str = "effective_annual"):
    """Forward rate between ``years_a`` and ``years_b`` implied by two zero rates.

    Works element-wise on numpy arrays as well as on floats.
    """
    if compounding not in ("effective_annual", "continuous"):
        raise ValueError(f"composicion no soportada: {compounding}")
    span = years_b - years_a
    if span <= 0:
        raise ValueError("years_b debe ser mayor que years_a")
    if compounding == "continuous":
        return (rate_b * years_b - rate_a * years_a) / span
    growth = (1.0 + rate_b) ** years_b / (1.0 + rate_a) ** years_a
    return growth ** (1.0 / span) - 1.0


def _ns_loadings(years: float, tau: float) -> tuple[float, float, float]:
    if tau <= 0:
        raise ValueError("tau debe ser positivo")
    x = years / tau
    if x < 1e-12:
        return 1.0, 1.0, 0.0
    slope = (1.0 - math.exp(-x)) / x
    return 1.0, slope, slope - math.exp(-x)


def ns_zero(years: float, betas: tuple[float, float, float], tau: float) -> float:
    """Nelson-Siegel zero rate: b0 + b1 L1 + b2 L2 with fixed ``tau``."""
    row = _ns_loadings(years, tau)
    return betas[0] * row[0] + betas[1] * row[1] + betas[2] * row[2]


def ns_fit_exact(
    tenors: Sequence[float], zeros: Sequence[float], tau: float
) -> tuple[float, float, float]:
    """Solve the 3x3 system so the Nelson-Siegel curve passes exactly through three nodes."""
    if len(tenors) != 3 or len(zeros) != 3:
        raise ValueError("ns_fit_exact requiere exactamente tres nodos")
    matrix = np.array([_ns_loadings(float(t), tau) for t in tenors], dtype=float)
    solution = np.linalg.solve(matrix, np.asarray(zeros, dtype=float))
    return float(solution[0]), float(solution[1]), float(solution[2])


def interp_zero(
    years: float,
    tenors: Sequence[float],
    zeros: Sequence[float],
    *,
    method: str = "ns",
    tau: float = 2.0,
) -> float:
    """Zero rate at ``years``; ValueError outside [min(tenors), max(tenors)] (no extrapolation).

    ``method="ns"`` fits Nelson-Siegel exactly through three nodes; ``"linear"`` interpolates
    linearly in the rate.
    """
    low, high = min(tenors), max(tenors)
    if not (low - 1e-12 <= years <= high + 1e-12):
        raise ValueError(f"plazo {years} fuera del rango [{low}, {high}]; sin extrapolacion")
    if method == "linear":
        order = np.argsort(np.asarray(tenors, dtype=float))
        return float(
            np.interp(
                years,
                np.asarray(tenors, dtype=float)[order],
                np.asarray(zeros, dtype=float)[order],
            )
        )
    if method == "ns":
        betas = ns_fit_exact(tenors, zeros, tau)
        return ns_zero(years, betas, tau)
    raise ValueError(f"metodo desconocido: {method}")


def par_yield(
    years: int, zero_fn: Callable[[float], float], compounding: str = "effective_annual"
) -> float:
    """Annual-coupon par yield for an integer maturity: (1 - DF_n) / sum(DF_1..DF_n)."""
    if int(years) != years or years < 1:
        raise ValueError("par_yield requiere un plazo entero positivo")
    factors = [
        discount_factor(zero_fn(float(t)), float(t), compounding) for t in range(1, years + 1)
    ]
    return (1.0 - factors[-1]) / sum(factors)
