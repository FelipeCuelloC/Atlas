"""Economic Brain foundations. Pure math is separate from fitted forecasts and live data."""

from __future__ import annotations

import math
from typing import Any

HORIZONS = (6, 12, 24, 48)


def _probability(value: float) -> None:
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("La probabilidad debe ser finita y estar entre 0 y 1.")


def cumulative_hazards(hazards: list[float], horizons: list[int]) -> dict[int, float | None]:
    """Monthly P(first event this month | survival so far), never occupancy probabilities."""
    if not horizons or any(type(h) is not int or h < 1 for h in horizons):
        raise ValueError("Horizontes en meses enteros positivos.")
    if len(set(horizons)) != len(horizons):
        raise ValueError("Horizontes únicos.")
    for value in hazards:
        _probability(value)
    survival = 1.0
    cumulative = []
    for value in hazards:
        survival *= 1 - value
        cumulative.append(1 - survival)
    return {h: cumulative[h - 1] if h <= len(cumulative) else None for h in horizons}


def exposure_expectation(
    weights: dict[str, float], probabilities: dict[str, float]
) -> dict[str, Any]:
    """Expected exposed economic weight is not P(a global recession). No renormalization."""
    if (
        not weights
        or abs(sum(weights.values()) - 1) > 1e-9
        or any(not math.isfinite(w) or w <= 0 for w in weights.values())
        or not set(probabilities) <= set(weights)
    ):
        raise ValueError(
            "Pesos exhaustivos, positivos y únicos; probabilidades dentro del universo."
        )
    for p in probabilities.values():
        _probability(p)
    coverage = sum(weights[c] for c in probabilities)
    expectation = sum(weights[c] * probabilities[c] for c in probabilities)
    return {
        "coverage": coverage,
        "unobserved_weight": 1 - coverage,
        "expected_exposed_weight": expectation,
        "global_event_probability": None,
        "exposed_weight_bounds": [expectation, expectation + 1 - coverage],
        "status": "partial_coverage" if coverage < 0.95 else "research_only",
    }


def scenario_risk(
    probabilities: list[float], paths: list[list[float]], *, capital_usd: float, cost_bps: float
) -> dict[str, Any]:
    """Caller supplies an exhaustive, mutually exclusive joint scenario distribution.

    Paths are total-return growth factors on one common monthly grid, starting at 1.
    This calculates conditional scenario risk, not an empirically calibrated forecast.
    """
    if (
        not paths
        or len(paths) != len(probabilities)
        or not math.isfinite(capital_usd)
        or capital_usd <= 0
        or not math.isfinite(cost_bps)
        or not 0 <= cost_bps <= 100
        or abs(sum(probabilities) - 1) > 1e-9
    ):
        raise ValueError("Escenarios conjuntos exhaustivos, capital positivo y costos explícitos.")
    for p in probabilities:
        _probability(p)
    if (
        len({len(p) for p in paths}) != 1
        or len(paths[0]) < 2
        or any(p[0] != 1 or any(not math.isfinite(v) or v < 0 for v in p) for p in paths)
    ):
        raise ValueError("Trayectorias válidas con la misma grilla temporal y base 1.")
    fee = 1 - cost_bps / 10000
    terminal = sum(p for p, path in zip(probabilities, paths, strict=True) if fee * path[-1] < 1)
    loss20 = sum(
        p for p, path in zip(probabilities, paths, strict=True) if min(path[1:]) * fee <= 0.8
    )
    expected = sum(
        p * path[-1] * fee * capital_usd for p, path in zip(probabilities, paths, strict=True)
    )
    return {
        "terminal_loss_probability": terminal,
        "initial_loss_20_probability": loss20,
        "expected_terminal_usd": expected,
        "capital_usd": capital_usd,
        "entry_cost_bps": cost_bps,
        "currency": "USD",
        "fx_included": False,
        "dividends": "included_in_supplied_paths",
        "interpretation": "conditional_joint_scenarios_not_calibrated_live_forecast",
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def status() -> dict[str, Any]:
    import json

    from atlas_finance.runtime import config_root

    catalog = json.loads((config_root() / "economic_events.json").read_text(encoding="utf-8"))
    events = [
        {
            **e,
            "status": "insufficient_evidence",
            "probability": None,
            "reason": "Faltan fuentes temporales, entrenamiento y validación por horizonte.",
            "horizons": [{"months": h, "probability": None} for h in HORIZONS],
        }
        for e in catalog["events"]
    ]
    return {
        "schema_version": 1,
        "status": "foundation_installed_models_not_validated",
        "horizons_months": list(HORIZONS),
        "events": events,
        "network_status": "temporal_causal_network_not_fitted",
        "portfolio_status": "SP500_total_return_inputs_and_joint_model_required",
        "live_probabilities_available": False,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
