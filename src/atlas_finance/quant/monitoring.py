from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl

THRESHOLDS = {
    "sharpe_drop": 0.50,
    "cagr_drop": 0.05,
    "max_drawdown_worsening": 0.05,
    "turnover_multiple": 1.50,
    "fundamental_coverage_watch_below": 0.50,
    "capacity_participation_multiple": 2.0,
}


def build_quant_monitoring(
    comparison: pl.DataFrame,
    fold_metrics: pl.DataFrame,
    *,
    fundamental_coverage: dict[str, object],
    previous_run_dir: Path | None,
    capacity_summary: pl.DataFrame | None = None,
) -> dict[str, object]:
    alerts: list[dict[str, object]] = []
    complete = comparison.filter(pl.col("status") == "complete")
    complete_count = complete.height
    coverage_fraction = float(fundamental_coverage.get("complete_fraction", 0.0))
    checks = [
        _check(
            "candidate_coverage",
            complete_count >= 3,
            f"{complete_count} strategies completed",
        ),
        _check(
            "fundamental_coverage",
            coverage_fraction >= THRESHOLDS["fundamental_coverage_watch_below"],
            f"{coverage_fraction:.1%} of expected symbol-dates have complete SEC factors",
        ),
        _check(
            "fold_metrics",
            not fold_metrics.is_empty(),
            f"{fold_metrics.height} strategy-fold observations",
        ),
    ]
    if capacity_summary is not None:
        minimum_capacity_coverage = (
            float(capacity_summary["coverage_fraction"].min())
            if not capacity_summary.is_empty()
            else 0.0
        )
        checks.append(
            _check(
                "capacity_coverage",
                minimum_capacity_coverage >= 0.90,
                f"{minimum_capacity_coverage:.1%} minimum ADV coverage",
            )
        )
    for check in checks:
        if not check["passed"]:
            alerts.append(
                {
                    "id": check["id"],
                    "severity": "warning",
                    "detail": check["detail"],
                }
            )

    fold_stability = _fold_stability(fold_metrics)
    previous_comparison = _load_previous_comparison(previous_run_dir)
    deltas, degradation_alerts = _degradation_deltas(comparison, previous_comparison)
    alerts.extend(degradation_alerts)
    previous_capacity = _load_previous_capacity(previous_run_dir)
    capacity_deltas, capacity_alerts = _capacity_deltas(capacity_summary, previous_capacity)
    alerts.extend(capacity_alerts)
    if previous_comparison is None:
        baseline = "established"
        status = "baseline_established_with_warnings" if alerts else "baseline_established"
    else:
        baseline = "compared"
        status = "watch" if alerts else "stable"
    return {
        "schema_version": 1,
        "status": status,
        "baseline": baseline,
        "previous_run_id": previous_run_dir.name if previous_run_dir else None,
        "thresholds": THRESHOLDS,
        "checks": checks,
        "fold_stability": fold_stability,
        "degradation_deltas": deltas,
        "capacity_baseline": (
            "unavailable"
            if capacity_summary is None
            else "compared"
            if previous_capacity is not None
            else "established"
        ),
        "capacity_deltas": capacity_deltas,
        "alerts": alerts,
        "recommendation": None,
        "research_only": True,
        "investment_ready": False,
        "live_trading": False,
    }


def _fold_stability(fold_metrics: pl.DataFrame) -> list[dict[str, object]]:
    if fold_metrics.is_empty() or "strategy_id" not in fold_metrics.columns:
        return []
    rows: list[dict[str, object]] = []
    for strategy_id in sorted(fold_metrics["strategy_id"].unique().to_list()):
        strategy = fold_metrics.filter(pl.col("strategy_id") == strategy_id)
        sharpes = [
            float(value)
            for value in strategy["sharpe_zero_risk_free"].to_list()
            if value is not None
        ]
        rows.append(
            {
                "strategy_id": strategy_id,
                "folds": len(sharpes),
                "positive_sharpe_fraction": (
                    sum(value > 0 for value in sharpes) / len(sharpes) if sharpes else None
                ),
                "worst_fold_sharpe": min(sharpes) if sharpes else None,
            }
        )
    return rows


def _load_previous_comparison(previous_run_dir: Path | None) -> pl.DataFrame | None:
    if previous_run_dir is None:
        return None
    path = previous_run_dir / "strategy_comparison.csv"
    if not path.is_file():
        return None
    return pl.read_csv(path, infer_schema_length=None, try_parse_dates=False)


def _load_previous_capacity(previous_run_dir: Path | None) -> pl.DataFrame | None:
    if previous_run_dir is None:
        return None
    path = previous_run_dir / "capacity_summary.csv"
    if not path.is_file():
        return None
    return pl.read_csv(path, infer_schema_length=None, try_parse_dates=False)


def _capacity_deltas(
    current: pl.DataFrame | None,
    previous: pl.DataFrame | None,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    if current is None or current.is_empty() or previous is None or previous.is_empty():
        return [], []
    prior = {
        (str(row["strategy_id"]), float(row["aum_usd"])): row
        for row in previous.iter_rows(named=True)
    }
    deltas: list[dict[str, object]] = []
    alerts: list[dict[str, object]] = []
    for row in current.iter_rows(named=True):
        strategy_id = str(row["strategy_id"])
        aum_usd = float(row["aum_usd"])
        old = prior.get((strategy_id, aum_usd))
        if old is None:
            continue
        participation_multiple = _multiple(row, old, "max_participation_rate")
        current_breaches = int(row.get("breach_rows") or 0)
        previous_breaches = int(old.get("breach_rows") or 0)
        breach_delta = current_breaches - previous_breaches
        payload = {
            "strategy_id": strategy_id,
            "aum_usd": aum_usd,
            "max_participation_multiple": participation_multiple,
            "breach_rows_delta": breach_delta,
        }
        deltas.append(payload)
        triggers = []
        if (
            participation_multiple is not None
            and participation_multiple > THRESHOLDS["capacity_participation_multiple"]
        ):
            triggers.append("participation_increase")
        if current_breaches > 0 and breach_delta > 0:
            triggers.append("new_capacity_breaches")
        if triggers:
            alerts.append(
                {
                    "id": f"capacity_degradation:{strategy_id}:{aum_usd:g}",
                    "severity": "warning",
                    "triggers": triggers,
                    "detail": payload,
                }
            )
    return deltas, alerts


def _degradation_deltas(
    current: pl.DataFrame,
    previous: pl.DataFrame | None,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    if previous is None:
        return [], []
    prior = {
        str(row["strategy_id"]): row
        for row in previous.filter(pl.col("status") == "complete").iter_rows(named=True)
    }
    deltas: list[dict[str, object]] = []
    alerts: list[dict[str, object]] = []
    for row in current.filter(pl.col("status") == "complete").iter_rows(named=True):
        strategy_id = str(row["strategy_id"])
        old = prior.get(strategy_id)
        if old is None:
            continue
        sharpe_delta = _delta(row, old, "sharpe_zero_risk_free")
        cagr_delta = _delta(row, old, "cagr")
        drawdown_delta = _delta(row, old, "max_drawdown")
        turnover_multiple = _multiple(row, old, "annualized_turnover")
        payload = {
            "strategy_id": strategy_id,
            "sharpe_delta": sharpe_delta,
            "cagr_delta": cagr_delta,
            "max_drawdown_delta": drawdown_delta,
            "turnover_multiple": turnover_multiple,
        }
        deltas.append(payload)
        triggers = []
        if sharpe_delta is not None and sharpe_delta < -THRESHOLDS["sharpe_drop"]:
            triggers.append("sharpe_drop")
        if cagr_delta is not None and cagr_delta < -THRESHOLDS["cagr_drop"]:
            triggers.append("cagr_drop")
        if (
            drawdown_delta is not None
            and drawdown_delta < -THRESHOLDS["max_drawdown_worsening"]
        ):
            triggers.append("max_drawdown_worsening")
        if turnover_multiple is not None and turnover_multiple > THRESHOLDS["turnover_multiple"]:
            triggers.append("turnover_increase")
        if triggers:
            alerts.append(
                {
                    "id": f"strategy_degradation:{strategy_id}",
                    "severity": "warning",
                    "triggers": triggers,
                    "detail": payload,
                }
            )
    return deltas, alerts


def _delta(current: dict[str, Any], previous: dict[str, Any], field: str) -> float | None:
    if current.get(field) is None or previous.get(field) is None:
        return None
    return float(current[field]) - float(previous[field])


def _multiple(current: dict[str, Any], previous: dict[str, Any], field: str) -> float | None:
    if current.get(field) is None or previous.get(field) in (None, 0, 0.0):
        return None
    return float(current[field]) / float(previous[field])


def _check(identifier: str, passed: bool, detail: str) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "detail": detail}
