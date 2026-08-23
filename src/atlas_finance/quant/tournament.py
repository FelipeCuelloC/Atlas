from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import polars as pl

from atlas_finance.quant.backtest import PortfolioBacktest, run_portfolio_backtest
from atlas_finance.quant.config import QuantConfig
from atlas_finance.quant.fundamentals import (
    enrich_features_with_fundamentals,
    load_point_in_time_fundamentals,
)
from atlas_finance.quant.metrics import summarize_backtest
from atlas_finance.quant.portfolio import build_strategy_decisions
from atlas_finance.quant.strategies import StrategyRegistry, StrategySpec
from atlas_finance.quant.validation import WalkForwardFold, evaluate_folds
from atlas_finance.storage import Warehouse


@dataclass(frozen=True)
class StrategyExperiment:
    spec: StrategySpec
    status: str
    decisions: pl.DataFrame
    backtest: PortfolioBacktest | None
    metrics: dict[str, object]
    fold_metrics: pl.DataFrame


@dataclass(frozen=True)
class TournamentResult:
    policy: str
    experiments: tuple[StrategyExperiment, ...]
    fundamentals: pl.DataFrame
    comparison: pl.DataFrame
    fold_metrics: pl.DataFrame
    coverage: dict[str, object]
    common_window: dict[str, object]

    @property
    def by_id(self) -> dict[str, StrategyExperiment]:
        return {experiment.spec.strategy_id: experiment for experiment in self.experiments}


def run_strategy_tournament(
    features: pl.DataFrame,
    *,
    warehouse: Warehouse,
    symbols: tuple[str, ...],
    registry: StrategyRegistry,
    config: QuantConfig,
    folds: tuple[WalkForwardFold, ...],
    exit_events: pl.DataFrame | None = None,
) -> TournamentResult:
    market_specs = tuple(
        strategy for strategy in registry.strategies if not strategy.requires_fundamentals
    )
    if not market_specs:
        raise ValueError("strategy registry requires at least one market-only candidate")
    preliminary = build_strategy_decisions(features, config=config, strategy=market_specs[0])
    decision_dates = tuple(sorted(set(preliminary["decision_date"].to_list())))
    fundamentals = load_point_in_time_fundamentals(
        warehouse,
        symbols=symbols,
        decision_dates=decision_dates,
    )
    enriched = enrich_features_with_fundamentals(features, fundamentals)

    experiments: list[StrategyExperiment] = []
    for spec in registry.strategies:
        strategy_features = enriched if spec.requires_fundamentals else features
        decisions = build_strategy_decisions(strategy_features, config=config, strategy=spec)
        if decisions.is_empty():
            experiments.append(
                StrategyExperiment(
                    spec=spec,
                    status="insufficient_data",
                    decisions=decisions,
                    backtest=None,
                    metrics={"status": "insufficient_data", "observations": 0},
                    fold_metrics=pl.DataFrame(),
                )
            )
            continue
        backtest = run_portfolio_backtest(
            features,
            decisions,
            transaction_cost_bps=config.costs.total_bps,
            exit_events=exit_events,
        )
        fold_metrics = evaluate_folds(backtest.equity, folds)
        experiments.append(
            StrategyExperiment(
                spec=spec,
                status="complete",
                decisions=decisions,
                backtest=backtest,
                metrics=summarize_backtest(backtest.equity),
                fold_metrics=fold_metrics,
            )
        )

    expected = len(decision_dates) * len(symbols)
    coverage = {
        "decision_dates": len(decision_dates),
        "symbols": len(symbols),
        "expected_symbol_dates": expected,
        "complete_fundamental_symbol_dates": fundamentals.height,
        "complete_fraction": fundamentals.height / expected if expected else 0.0,
        "availability_rule": "filed_date < decision_date; usable from next calendar day",
        "vendor_vintage_reconstruction": False,
    }
    common_window, common_metrics = _common_window_metrics(experiments)
    comparison = _comparison_frame(experiments, common_metrics=common_metrics)
    combined_folds = _combined_fold_metrics(experiments)
    return TournamentResult(
        policy=registry.comparison_policy,
        experiments=tuple(experiments),
        fundamentals=fundamentals,
        comparison=comparison,
        fold_metrics=combined_folds,
        coverage=coverage,
        common_window=common_window,
    )


def tournament_payload(result: TournamentResult) -> dict[str, object]:
    return {
        "schema_version": 1,
        "comparison_policy": result.policy,
        "automatic_winner": None,
        "recommendation": None,
        "strategies": [
            {
                **experiment.spec.to_dict(),
                "status": experiment.status,
                "metrics": experiment.metrics,
                "decision_rows": experiment.decisions.height,
                "rebalance_dates": (
                    experiment.decisions["decision_date"].n_unique()
                    if not experiment.decisions.is_empty()
                    else 0
                ),
            }
            for experiment in result.experiments
        ],
        "fundamental_coverage": result.coverage,
        "common_evaluation_window": result.common_window,
        "research_only": True,
        "investment_ready": False,
        "live_trading": False,
    }


def _comparison_frame(
    experiments: list[StrategyExperiment],
    *,
    common_metrics: dict[str, dict[str, object]],
) -> pl.DataFrame:
    rows: list[dict[str, Any]] = []
    for experiment in experiments:
        metrics = experiment.metrics
        rows.append(
            {
                "strategy_id": experiment.spec.strategy_id,
                "label": experiment.spec.label,
                "status": experiment.status,
                "requires_fundamentals": experiment.spec.requires_fundamentals,
                "decision_rows": experiment.decisions.height,
                "rebalance_dates": (
                    experiment.decisions["decision_date"].n_unique()
                    if not experiment.decisions.is_empty()
                    else 0
                ),
                "cagr": metrics.get("cagr"),
                "sharpe_zero_risk_free": metrics.get("sharpe_zero_risk_free"),
                "max_drawdown": metrics.get("max_drawdown"),
                "annualized_turnover": metrics.get("annualized_turnover"),
                "observations": metrics.get("observations", 0),
                "common_window_cagr": common_metrics.get(
                    experiment.spec.strategy_id, {}
                ).get("cagr"),
                "common_window_sharpe": common_metrics.get(
                    experiment.spec.strategy_id, {}
                ).get("sharpe_zero_risk_free"),
                "common_window_max_drawdown": common_metrics.get(
                    experiment.spec.strategy_id, {}
                ).get("max_drawdown"),
                "common_window_annualized_turnover": common_metrics.get(
                    experiment.spec.strategy_id, {}
                ).get("annualized_turnover"),
                "common_window_observations": common_metrics.get(
                    experiment.spec.strategy_id, {}
                ).get("observations"),
            }
        )
    return pl.DataFrame(rows, strict=False, infer_schema_length=None)


def _common_window_metrics(
    experiments: list[StrategyExperiment],
) -> tuple[dict[str, object], dict[str, dict[str, object]]]:
    complete = [experiment for experiment in experiments if experiment.backtest is not None]
    if not complete:
        return {"status": "unavailable"}, {}
    starts = [
        date_value
        for experiment in complete
        if (date_value := experiment.metrics.get("start_date")) is not None
    ]
    ends = [
        date_value
        for experiment in complete
        if (date_value := experiment.metrics.get("end_date")) is not None
    ]
    if len(starts) != len(complete) or len(ends) != len(complete):
        return {"status": "unavailable"}, {}
    start = max(str(value) for value in starts)
    end = min(str(value) for value in ends)
    metrics: dict[str, dict[str, object]] = {}
    for experiment in complete:
        assert experiment.backtest is not None
        window = experiment.backtest.equity.filter(
            (pl.col("date") >= pl.lit(start).str.to_date())
            & (pl.col("date") <= pl.lit(end).str.to_date())
        )
        metrics[experiment.spec.strategy_id] = summarize_backtest(window)
    observations = {int(values["observations"]) for values in metrics.values()}
    return (
        {
            "status": "complete",
            "start_date": start,
            "end_date": end,
            "strategies": len(metrics),
            "same_observation_count": len(observations) == 1,
            "observations": min(observations) if observations else 0,
        },
        metrics,
    )


def _combined_fold_metrics(experiments: list[StrategyExperiment]) -> pl.DataFrame:
    frames = [
        experiment.fold_metrics.with_columns(
            pl.lit(experiment.spec.strategy_id).alias("strategy_id")
        ).select("strategy_id", pl.all().exclude("strategy_id"))
        for experiment in experiments
        if not experiment.fold_metrics.is_empty()
    ]
    return pl.concat(frames, how="diagonal_relaxed") if frames else pl.DataFrame()
