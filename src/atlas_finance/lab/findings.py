"""Turn the trial ledger into what a person reads: what held up, what did not, and why."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from atlas_finance.lab import estimators as est
from atlas_finance.lab import ledger

PROPOSAL = "proposal_for_human_review"
REJECTED = "rejected"


def apply_bar(
    metrics: dict[str, Any], deflated_probability: float, bar: dict[str, Any]
) -> list[str]:
    """Reasons a portfolio fails the bar; empty means it may be proposed to a person."""
    reasons = []
    if (metrics.get("common_observations") or 0) < bar["minimum_observations"]:
        reasons.append("muestra corta")
    if deflated_probability < bar["minimum_deflated_sharpe_probability"]:
        reasons.append("su ventaja sobre el índice cabe en el azar de tantas pruebas")
    if (metrics.get("alpha_t_stat") or 0.0) < bar["minimum_alpha_t_stat"]:
        reasons.append("sin alfa significativa frente a igual peso")
    if (metrics.get("block_win_fraction") or 0.0) < bar["minimum_block_win_fraction"]:
        reasons.append("no le gana al índice de forma estable")
    if (
        bar.get("require_positive_stress_alpha")
        and (metrics.get("stress_alpha_annual") or 0.0) <= 0
    ):
        reasons.append("el alfa desaparece con costos altos")
    return reasons


def _latest_per_spec(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Most recent successful result of each spec (a spec reruns when new data arrives)."""
    latest: dict[str, dict[str, Any]] = {}
    for record in ledger.results(records):
        if record.get("status") == "ok":
            latest[record["spec_hash"]] = record
    return list(latest.values())


def build_findings(runtime_root: Path, bar: dict[str, Any]) -> dict[str, Any]:
    records = ledger.read_ledger(ledger.ledger_path(runtime_root))
    all_results = ledger.results(records)
    current = _latest_per_spec(records)
    by_family: dict[str, list[dict[str, Any]]] = {}
    for record in current:
        by_family.setdefault(record["family"], []).append(record)

    portfolios = by_family.get("portfolio", [])
    trials = ledger.distinct_specs(records, family="portfolio")
    # A long-only equity portfolio has a high Sharpe just because the market rose, so what is
    # deflated is the Sharpe of the return over the equal-weight benchmark.
    active_sharpes = np.array(
        [
            p["metrics"]["active_sharpe_daily"]
            for p in portfolios
            if p["metrics"].get("active_sharpe_daily") is not None
        ]
    )
    luck = est.expected_maximum_sharpe(active_sharpes, trials)
    leaderboard = []
    for record in portfolios:
        metrics = record["metrics"]
        if metrics.get("active_sharpe_daily") is None:
            continue
        probability = est.deflated_sharpe_from_moments(
            metrics["active_sharpe_daily"],
            observations=int(metrics["common_observations"]),
            skewness=metrics.get("active_skewness") or 0.0,
            kurtosis=metrics.get("active_kurtosis") or 3.0,
            benchmark_sharpe=luck,
        )
        reasons = apply_bar(metrics, probability, bar)
        leaderboard.append(
            {
                "name": record["name"],
                "params": record["params"],
                "data_end": record["data_end"],
                "sharpe": metrics.get("sharpe"),
                "benchmark_sharpe": metrics.get("benchmark_sharpe"),
                "annual_return": metrics.get("annual_return"),
                "benchmark_annual_return": metrics.get("benchmark_annual_return"),
                "max_drawdown": metrics.get("max_drawdown"),
                "annual_turnover": metrics.get("annual_turnover"),
                "alpha_annual": metrics.get("alpha_annual"),
                "alpha_t_stat": metrics.get("alpha_t_stat"),
                "stress_alpha_annual": metrics.get("stress_alpha_annual"),
                "block_win_fraction": metrics.get("block_win_fraction"),
                "deflated_probability": probability,
                "status": PROPOSAL if not reasons else REJECTED,
                "reasons": reasons,
            }
        )
    leaderboard.sort(key=lambda row: (row["alpha_t_stat"] is None, -(row["alpha_t_stat"] or 0.0)))

    signals = sorted(
        (
            {"name": record["name"], **record["params"], **record["metrics"]}
            for record in by_family.get("signal_ic", [])
        ),
        key=lambda row: -abs(row.get("ic_t_stat") or 0.0),
    )
    refutations = [
        {"name": record["name"], **record["params"], **record["metrics"]}
        for record in by_family.get("refute", [])
    ]
    risk: dict[str, Any] = {"garch": [], "betas": []}
    for record in by_family.get("risk", []):
        kind = record["params"]["kind"]
        if kind == "garch":
            risk["garch"].append({"symbol": record["params"]["symbol"], **record["metrics"]})
        elif kind == "market_beta":
            risk["betas"].append({"symbol": record["params"]["symbol"], **record["metrics"]})
        else:
            risk[kind] = record["metrics"]
    risk["garch"].sort(key=lambda row: -(row.get("volatility_ratio") or 0.0))
    risk["betas"].sort(key=lambda row: row["symbol"])

    proposals = [row for row in leaderboard if row["status"] == PROPOSAL]
    return {
        "schema_version": 1,
        "data_end": max((record["data_end"] for record in current), default=None),
        "counts": {
            "ledger_records": len(records),
            "results": len(all_results),
            "failed": sum(1 for record in all_results if record.get("status") == "failed"),
            "distinct_experiments": ledger.distinct_specs(records),
            "portfolio_trials": trials,
            "proposals": len(proposals),
            "refuted": sum(1 for row in refutations if row.get("refuted")),
            "refutation_attempts": len(refutations),
        },
        "luck_sharpe_annual": luck * math.sqrt(est.TRADING_DAYS),
        "bar": bar,
        "proposals": proposals,
        "portfolios": leaderboard[:40],
        "signals": signals,
        "refutations": refutations,
        "risk": risk,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def recent_trials(runtime_root: Path, limit: int = 100) -> dict[str, Any]:
    records = ledger.results(ledger.read_ledger(ledger.ledger_path(runtime_root)))
    rows = [
        {
            "sequence": record["sequence"],
            "recorded_at": record["recorded_at"],
            "family": record["family"],
            "name": record["name"],
            "status": record["status"],
            "duration_seconds": record.get("duration_seconds"),
            "error": record.get("error"),
            "data_end": record["data_end"],
        }
        for record in records[-limit:][::-1]
    ]
    return {"schema_version": 1, "count": len(records), "trials": rows}
