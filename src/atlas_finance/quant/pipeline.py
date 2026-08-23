from __future__ import annotations

import hashlib
import html
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from atlas_finance import __version__
from atlas_finance.daily import DailyRunError, load_watchlist
from atlas_finance.quant.backtest import PortfolioBacktest, run_portfolio_backtest
from atlas_finance.quant.capacity import (
    CapacityConfigError,
    CapacityResult,
    analyze_capacity,
    load_capacity_config,
    run_cost_robustness,
)
from atlas_finance.quant.config import QuantConfigError, load_quant_config
from atlas_finance.quant.dataset import QuantDatasetError, load_quant_dataset
from atlas_finance.quant.evidence import (
    EvidenceConfigError,
    EvidenceResult,
    evaluate_statistical_evidence,
    load_evidence_config,
)
from atlas_finance.quant.execution_impact import (
    ExecutionImpactError,
    ExecutionImpactResult,
    analyze_execution_impact,
    load_execution_impact_config,
)
from atlas_finance.quant.forward_validation import (
    ForwardValidationError,
    ForwardValidationResult,
    commit_forward_record,
    load_forward_validation_config,
    prepare_forward_validation,
)
from atlas_finance.quant.metrics import summarize_backtest
from atlas_finance.quant.monitoring import build_quant_monitoring
from atlas_finance.quant.portfolio import (
    build_equal_weight_decisions,
    build_strategy_decisions,
)
from atlas_finance.quant.robust_optimization import (
    RobustOptimizationError,
    RobustOptimizationResult,
    load_optimization_config,
    run_walk_forward_optimization,
)
from atlas_finance.quant.strategies import StrategyConfigError, load_strategy_registry
from atlas_finance.quant.tournament import run_strategy_tournament, tournament_payload
from atlas_finance.quant.universe import UniverseConfigError, load_universe_contract
from atlas_finance.quant.validation import (
    evaluate_folds,
    folds_frame,
    make_walk_forward_folds,
    validate_folds,
)
from atlas_finance.storage import Warehouse


class QuantRunError(RuntimeError):
    """Raised when the Stage 3 quantitative baseline cannot complete safely."""


@dataclass(frozen=True)
class QuantRunOutcome:
    run_id: str
    artifact_dir: Path
    report_path: Path
    warehouse_path: Path
    summary: dict[str, object]


def run_quant_baseline(
    runtime_root: Path,
    *,
    watchlist_path: Path,
    config_path: Path,
    as_of: date,
    strategies_path: Path | None = None,
    universe_path: Path | None = None,
    capacity_path: Path | None = None,
    optimization_path: Path | None = None,
    execution_impact_path: Path | None = None,
    exit_returns_path: Path | None = None,
    evidence_path: Path | None = None,
    forward_validation_path: Path | None = None,
) -> QuantRunOutcome:
    runtime_root = runtime_root.resolve()
    started = datetime.now(UTC)
    try:
        watchlist = load_watchlist(watchlist_path)
        config = load_quant_config(config_path)
        strategy_registry = load_strategy_registry(
            strategies_path or config_path.with_name("quant_strategies.json")
        )
        universe = load_universe_contract(
            universe_path or config_path.with_name("quant_universe.json")
        )
        capacity_config = load_capacity_config(
            capacity_path or config_path.with_name("quant_capacity.json")
        )
        optimization_config = load_optimization_config(
            optimization_path or config_path.with_name("quant_optimization.json")
        )
        execution_impact_config = load_execution_impact_config(
            execution_impact_path or config_path.with_name("quant_execution_impact.json")
        )
        evidence_config = load_evidence_config(
            evidence_path or config_path.with_name("quant_evidence.json")
        )
        forward_config = load_forward_validation_config(
            forward_validation_path
            or config_path.with_name("quant_forward_validation.json")
        )
    except (
        DailyRunError,
        QuantConfigError,
        StrategyConfigError,
        UniverseConfigError,
        CapacityConfigError,
        RobustOptimizationError,
        ExecutionImpactError,
        EvidenceConfigError,
        ForwardValidationError,
    ) as exc:
        raise QuantRunError(str(exc)) from exc

    if universe.backfilled_current_snapshot and set(watchlist) != set(universe.symbols):
        raise QuantRunError(
            "current snapshot universe symbols must exactly match the operational watchlist"
        )
    exit_events = _load_exit_events(exit_returns_path)
    if universe.survivorship_controlled and exit_events is None:
        raise QuantRunError(
            "survivorship-controlled universe requires verified --exit-returns"
        )
    experiment_symbols = list(universe.symbols)
    if set(evidence_config.strategy_ids) != {
        strategy.strategy_id for strategy in strategy_registry.strategies
    }:
        raise QuantRunError(
            "statistical evidence cohort must exactly match the strategy registry"
        )
    if forward_config.strategy_id not in {
        strategy.strategy_id for strategy in strategy_registry.strategies
    }:
        raise QuantRunError("forward-validation strategy is absent from the registry")

    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    try:
        dataset = load_quant_dataset(
            warehouse,
            symbols=experiment_symbols,
            as_of=as_of,
            config=config,
            universe=universe,
        )
        primary_spec = next(
            (
                strategy
                for strategy in strategy_registry.strategies
                if strategy.strategy_id == "factor_momentum_low_volatility"
            ),
            None,
        )
        if primary_spec is None:
            raise ValueError("strategy registry is missing the backward-compatible primary")
        factor_decisions = build_strategy_decisions(
            dataset.features,
            config=config,
            strategy=primary_spec,
        )
        monthly_decisions = build_equal_weight_decisions(
            dataset.features, config=config, buy_and_hold=False
        )
        buy_hold_decisions = build_equal_weight_decisions(
            dataset.features, config=config, buy_and_hold=True
        )
        factor = run_portfolio_backtest(
            dataset.features,
            factor_decisions,
            transaction_cost_bps=config.costs.total_bps,
            exit_events=exit_events,
        )
        monthly = run_portfolio_backtest(
            dataset.features,
            monthly_decisions,
            transaction_cost_bps=config.costs.total_bps,
            exit_events=exit_events,
        )
        buy_hold = run_portfolio_backtest(
            dataset.features,
            buy_hold_decisions,
            transaction_cost_bps=config.costs.total_bps,
            exit_events=exit_events,
        )
        optimization = run_walk_forward_optimization(
            dataset.features,
            quant_config=config,
            optimization_config=optimization_config,
        )
        optimized = run_portfolio_backtest(
            dataset.features,
            optimization.decisions,
            transaction_cost_bps=config.costs.total_bps,
            exit_events=exit_events,
        )
    except (QuantDatasetError, RobustOptimizationError, ValueError) as exc:
        raise QuantRunError(str(exc)) from exc

    replay = run_portfolio_backtest(
        dataset.features,
        factor_decisions,
        transaction_cost_bps=config.costs.total_bps,
        exit_events=exit_events,
    )
    deterministic_replay = _backtests_equal(factor, replay)
    active_dates = factor.equity.filter(pl.col("invested_weight_end") > 1e-12)["date"].to_list()
    folds = make_walk_forward_folds(active_dates, config=config.validation)
    fold_errors = validate_folds(folds)
    fold_table = folds_frame(folds)
    fold_metrics = evaluate_folds(factor.equity, folds)
    try:
        tournament = run_strategy_tournament(
            dataset.features,
            warehouse=warehouse,
            symbols=dataset.symbols,
            registry=strategy_registry,
            config=config,
            folds=folds,
            exit_events=exit_events,
        )
    except ValueError as exc:
        raise QuantRunError(str(exc)) from exc
    candidate_metrics = {
        experiment.spec.strategy_id: experiment.metrics
        for experiment in tournament.experiments
    }
    metrics = {
        **{
            experiment.spec.strategy_id: experiment.metrics
            for experiment in tournament.experiments
            if experiment.status == "complete"
        },
        "equal_weight_monthly": summarize_backtest(monthly.equity),
        "equal_weight_buy_hold": summarize_backtest(buy_hold.equity),
        optimization_config.strategy_id: summarize_backtest(optimized.equity),
    }
    complete_experiments = {
        experiment.spec.strategy_id: experiment
        for experiment in tournament.experiments
        if experiment.backtest is not None
    }
    try:
        trades_by_strategy = {
            strategy_id: experiment.backtest.trades
            for strategy_id, experiment in complete_experiments.items()
            if experiment.backtest is not None
        }
        trades_by_strategy[optimization_config.strategy_id] = optimized.trades
        decisions_by_strategy = {
            strategy_id: experiment.decisions
            for strategy_id, experiment in complete_experiments.items()
        }
        decisions_by_strategy[optimization_config.strategy_id] = optimization.decisions
        capacity = analyze_capacity(
            dataset.features,
            trades_by_strategy=trades_by_strategy,
            config=capacity_config,
        )
        execution_impact = analyze_execution_impact(
            dataset.features,
            trades_by_strategy=trades_by_strategy,
            config=execution_impact_config,
        )
        robustness = run_cost_robustness(
            dataset.features,
            decisions_by_strategy=decisions_by_strategy,
            cost_scenarios_bps=capacity_config.cost_scenarios_bps,
            base_cost_bps=config.costs.total_bps,
            exit_events=exit_events,
        )
        evidence = evaluate_statistical_evidence(
            {
                experiment.spec.strategy_id: (
                    experiment.backtest.equity
                    if experiment.backtest is not None
                    else pl.DataFrame(schema={"date": pl.Date, "net_return": pl.Float64})
                )
                for experiment in tournament.experiments
            },
            folds=folds,
            config=evidence_config,
        )
    except (
        CapacityConfigError,
        ExecutionImpactError,
        EvidenceConfigError,
        ValueError,
    ) as exc:
        raise QuantRunError(f"capacity, robustness or evidence analysis failed: {exc}") from exc
    previous_run_dir = _latest_quant_run_directory(runtime_root)
    monitoring = build_quant_monitoring(
        tournament.comparison,
        tournament.fold_metrics,
        fundamental_coverage=tournament.coverage,
        previous_run_dir=previous_run_dir,
        capacity_summary=capacity.summary,
    )
    stress_tests = _run_stress_tests(
        dataset.features,
        factor_decisions,
        base_cost_bps=config.costs.total_bps,
        exit_events=exit_events,
    )
    latest_portfolio = _latest_portfolio(factor_decisions)
    try:
        forward_validation = prepare_forward_validation(
            runtime_root / "state" / "quant_forward_validation.jsonl",
            dataset.features,
            latest_portfolio=latest_portfolio,
            as_of=as_of,
            issued_at=started,
            data_sha256=dataset.data_sha256,
            config=forward_config,
            register_current=started.astimezone(UTC).date()
            in {as_of, as_of + date.resolution},
        )
    except ForwardValidationError as exc:
        raise QuantRunError(f"forward validation failed: {exc}") from exc
    audit = _audit_run(
        dataset=dataset,
        config=config,
        decisions=factor_decisions,
        backtest=factor,
        deterministic_replay=deterministic_replay,
        fold_count=len(folds),
        fold_errors=fold_errors,
        baselines_present=bool(monthly.equity.height and buy_hold.equity.height),
        tournament=tournament,
        universe=universe,
        capacity=capacity,
        optimization=optimization,
        optimized_backtest=optimized,
        execution_impact=execution_impact,
        exit_events=exit_events,
        evidence=evidence,
        forward_validation=forward_validation,
    )

    exit_fingerprint_frame = (
        exit_events
        if exit_events is not None
        else pl.DataFrame(
            schema={"symbol": pl.String, "last_trade_date": pl.Date, "status": pl.String}
        )
    )
    core_fingerprint = _frames_sha256(
        factor_decisions,
        factor.equity,
        factor.trades,
        monthly.equity,
        buy_hold.equity,
        fold_table,
        tournament.comparison,
        tournament.fold_metrics,
        tournament.fundamentals,
        capacity.trades,
        capacity.summary,
        optimization.decisions,
        optimization.diagnostics,
        optimized.equity,
        optimized.trades,
        execution_impact.trade_scenarios,
        execution_impact.bucket_schedule,
        execution_impact.summary,
        exit_fingerprint_frame,
        robustness,
        evidence.oos_returns,
        evidence.summary,
        forward_validation.evaluations,
    )
    run_id = f"quant-{started.strftime('%Y%m%dT%H%M%S%fZ')}-{dataset.data_sha256[:8]}"
    output_dir = runtime_root / "artifacts" / "quant" / run_id
    output_dir.mkdir(parents=True, exist_ok=False)

    comparisons = _comparisons(metrics)
    summary: dict[str, object] = {
        "run_id": run_id,
        "status": audit["status"],
        "research_ready": audit["research_ready"],
        "investment_ready": False,
        "strategy": "factor_momentum_low_volatility",
        "as_of": as_of.isoformat(),
        "universe": experiment_symbols,
        "universe_policy": config.universe_policy,
        "universe_contract": universe.summary(),
        "security_lifecycle": {
            "status": (
                "verified"
                if universe.survivorship_controlled and exit_events is not None
                else "current_snapshot_limitation"
            ),
            "verified_exit_events": exit_events.height if exit_events is not None else 0,
            "forced_primary_exits": factor.trades.filter(
                pl.col("event_type") == "forced_delisting_exit"
            ).height,
            "liquidation_policy": (
                "last_verified_close_on_or_before_delisting"
                if exit_events is not None
                else None
            ),
            "recommendation": None,
        },
        "data_start": dataset.start_date.isoformat(),
        "data_end": dataset.end_date.isoformat(),
        "factor_metrics": metrics["factor_momentum_low_volatility"],
        "candidate_metrics": candidate_metrics,
        "tournament": {
            "comparison_policy": tournament.policy,
            "strategy_count": len(tournament.experiments),
            "complete_strategies": sum(
                experiment.status == "complete" for experiment in tournament.experiments
            ),
            "fundamental_coverage": tournament.coverage,
            "common_evaluation_window": tournament.common_window,
            "automatic_winner": None,
        },
        "monitoring": {
            "status": monitoring["status"],
            "baseline": monitoring["baseline"],
            "alerts": len(monitoring["alerts"]),
        },
        "capacity": {
            "status": capacity.payload["status"],
            "policy": capacity.payload["policy"],
            "aum_scenarios_usd": list(capacity_config.aum_scenarios_usd),
            "participation_limit": capacity_config.participation_limit,
            "strategy_scenarios": capacity.payload["strategy_scenarios"],
            "fully_covered_scenarios": capacity.payload["fully_covered_scenarios"],
            "automatic_aum": None,
        },
        "optimization": {
            "status": optimization.payload["status"],
            "policy": optimization.payload["policy"],
            "strategy_id": optimization.payload["strategy_id"],
            "decision_count": optimization.payload["decision_count"],
            "training_sessions": optimization_config.training_sessions,
            "asset_max_weight": optimization_config.max_weight,
            "sector_max_weight": optimization_config.sector_max_weight,
            "design_aum_usd": optimization_config.design_aum_usd,
            "metrics": metrics[optimization_config.strategy_id],
            "automatic_selection": None,
            "recommendation": None,
        },
        "execution_impact": {
            "status": execution_impact.payload["status"],
            "policy": execution_impact.payload["policy"],
            "trade_scenarios": execution_impact.payload["trade_scenarios"],
            "intraday_bucket_rows": execution_impact.payload["intraday_bucket_rows"],
            "coverage_fraction": execution_impact.payload["coverage_fraction"],
            "observed_intraday_data": False,
            "orders_created": 0,
            "recommendation": None,
        },
        "robustness": {
            "status": "complete" if not robustness.is_empty() else "unavailable",
            "cost_scenarios_bps": sorted(
                set((*capacity_config.cost_scenarios_bps, config.costs.total_bps))
            ),
            "strategy_scenarios": robustness.height,
            "automatic_selection": None,
        },
        "evidence": {
            "status": evidence.payload["status"],
            "policy": evidence.payload["policy"],
            "registration_status": evidence.payload["registration"]["status"],
            "prospective": evidence.payload["registration"]["prospective"],
            "prior_exposure_to_results": evidence.payload["registration"][
                "prior_exposure_to_results"
            ],
            "oos_folds": evidence.payload["oos_folds"],
            "common_oos_observations": evidence.payload["common_oos_observations"],
            "complete_strategies": evidence.payload["complete_strategies"],
            "confidence_level": evidence.payload["cohort"]["confidence_level"],
            "bootstrap_samples": evidence.payload["cohort"]["bootstrap_samples"],
            "block_size_sessions": evidence.payload["cohort"]["block_size_sessions"],
            "declared_total_trials": evidence.payload["cohort"]["declared_total_trials"],
            "deflated_sharpe_benchmark_annualized": evidence.payload[
                "deflated_sharpe_benchmark_annualized"
            ],
            "reality_check_p_value": evidence.payload["reality_check"]["p_value"],
            "reality_check_threshold_crossed": evidence.payload["reality_check"][
                "threshold_crossed"
            ],
            "claim_allowed": evidence.payload["reality_check"]["claim_allowed"],
            "statistical_significance_claim": None,
            "automatic_selection": None,
        },
        "forward_validation": {
            "status": forward_validation.payload["status"],
            "policy": forward_validation.payload["policy"],
            "chain_verified": forward_validation.payload["chain_verified"],
            "ledger_records": forward_validation.payload["ledger_records"],
            "current_forecast_id": forward_validation.payload["current_forecast_id"],
            "current_issued_as_of": forward_validation.payload["current_issued_as_of"],
            "horizons_sessions": forward_validation.payload["horizons_sessions"],
            "entry_cost_bps": forward_validation.payload["entry_cost_bps"],
            "complete_evaluations": forward_validation.payload["complete_evaluations"],
            "pending_evaluations": forward_validation.payload["pending_evaluations"],
            "ledger_assurance": forward_validation.payload["ledger_assurance"],
            "automatic_promotion": None,
            "recommendation": None,
        },
        "comparisons": comparisons,
        "latest_portfolio": latest_portfolio,
        "folds": len(folds),
        "transaction_cost_bps": config.costs.total_bps,
        "known_limitations": audit["known_limitations"],
        "recommendation": None,
        "live_trading": False,
    }
    dataset_manifest = {
        "as_of": as_of.isoformat(),
        "data_sha256": dataset.data_sha256,
        "symbols": list(dataset.symbols),
        "providers": list(dataset.providers),
        "source_hashes": list(dataset.source_hashes),
        "rows": dataset.prices.height,
        "start_date": dataset.start_date.isoformat(),
        "end_date": dataset.end_date.isoformat(),
        "price_field": config.price_field,
        "availability_policy": "next_bar",
        "universe_policy": config.universe_policy,
        "point_in_time_vendor_vintages": False,
        "immutable_adjustment_snapshot_archived": bool(dataset.source_hashes),
        "historical_exit_snapshot_archived": exit_events is not None,
        "fundamental_availability_policy": (
            "SEC filed_date strictly before decision; usable next calendar day"
        ),
        "fundamental_vendor_vintages": False,
        "universe_contract": universe.summary(),
        "universe_contract_sha256": universe.contract_sha256,
        "capacity_policy": capacity_config.policy,
        "optimization_policy": optimization_config.policy,
        "execution_impact_policy": execution_impact_config.policy,
        "evidence_policy": evidence_config.policy,
        "evidence_cohort_id": evidence_config.cohort_id,
        "evidence_contract_sha256": evidence_config.contract_sha256,
        "forward_validation_policy": forward_config.policy,
    }
    validation_summary = {
        "method": "expanding_walk_forward_purged",
        "folds": len(folds),
        "errors": fold_errors,
        "config": config.to_dict()["validation"],
        "note": (
            "The baseline has fixed factor weights. Folds are out-of-sample reporting windows, "
            "not a claim that parameters were learned."
        ),
    }

    dataset.features.write_parquet(output_dir / "features.parquet")
    factor_decisions.write_csv(output_dir / "decisions.csv")
    factor.positions.write_csv(output_dir / "positions.csv")
    factor.trades.write_csv(output_dir / "trades.csv")
    factor.equity.write_csv(output_dir / "equity.csv")
    monthly.equity.write_csv(output_dir / "baseline_equal_weight_monthly.csv")
    buy_hold.equity.write_csv(output_dir / "baseline_equal_weight_buy_hold.csv")
    fold_table.write_csv(output_dir / "folds.csv")
    fold_metrics.write_csv(output_dir / "fold_metrics.csv")
    tournament.comparison.write_csv(output_dir / "strategy_comparison.csv")
    tournament.fold_metrics.write_csv(output_dir / "strategy_fold_metrics.csv")
    tournament.fundamentals.write_csv(output_dir / "fundamentals_pit.csv")
    capacity.summary.write_csv(output_dir / "capacity_summary.csv")
    capacity.trades.write_csv(output_dir / "capacity_trades.csv")
    optimization.decisions.write_csv(output_dir / "optimized_decisions.csv")
    optimization.diagnostics.write_csv(output_dir / "optimization_diagnostics.csv")
    optimized.equity.write_csv(output_dir / "optimized_equity.csv")
    optimized.positions.write_csv(output_dir / "optimized_positions.csv")
    optimized.trades.write_csv(output_dir / "optimized_trades.csv")
    execution_impact.trade_scenarios.write_csv(
        output_dir / "execution_impact_trades.csv"
    )
    execution_impact.bucket_schedule.write_csv(
        output_dir / "execution_intraday_schedule.csv"
    )
    execution_impact.summary.write_csv(output_dir / "execution_impact_summary.csv")
    robustness.write_csv(output_dir / "robustness_cost_scenarios.csv")
    evidence.oos_returns.write_csv(output_dir / "oos_returns.csv")
    evidence.summary.write_csv(output_dir / "statistical_evidence_summary.csv")
    forward_validation.evaluations.write_csv(output_dir / "forward_evaluations.csv")
    if exit_events is not None:
        exit_events.write_csv(output_dir / "verified_exit_returns.csv")
    strategy_root = output_dir / "strategies"
    for experiment in tournament.experiments:
        strategy_dir = strategy_root / experiment.spec.strategy_id
        strategy_dir.mkdir(parents=True, exist_ok=False)
        experiment.decisions.write_csv(strategy_dir / "decisions.csv")
        _write_json(strategy_dir / "metrics.json", experiment.metrics)
        experiment.fold_metrics.write_csv(strategy_dir / "fold_metrics.csv")
        if experiment.backtest is not None:
            experiment.backtest.equity.write_csv(strategy_dir / "equity.csv")
            experiment.backtest.positions.write_csv(strategy_dir / "positions.csv")
            experiment.backtest.trades.write_csv(strategy_dir / "trades.csv")
    _write_json(output_dir / "config.json", config.to_dict())
    _write_json(output_dir / "dataset_manifest.json", dataset_manifest)
    _write_json(output_dir / "metrics.json", metrics)
    _write_json(output_dir / "stress_tests.json", stress_tests)
    _write_json(output_dir / "validation.json", validation_summary)
    _write_json(output_dir / "audit.json", audit)
    _write_json(output_dir / "latest_portfolio.json", latest_portfolio)
    _write_json(output_dir / "strategy_registry.json", strategy_registry.to_dict())
    _write_json(output_dir / "tournament.json", tournament_payload(tournament))
    _write_json(output_dir / "monitoring.json", monitoring)
    _write_json(output_dir / "universe_contract.json", universe.to_dict())
    _write_json(output_dir / "capacity.json", capacity.payload)
    _write_json(output_dir / "optimization.json", optimization.payload)
    _write_json(output_dir / "execution_impact.json", execution_impact.payload)
    _write_json(output_dir / "evidence_contract.json", evidence_config.to_dict())
    _write_json(output_dir / "statistical_evidence.json", evidence.payload)
    _write_json(output_dir / "forward_validation.json", forward_validation.payload)
    _write_json(output_dir / "forward_record.json", forward_validation.current_record)
    _write_json(output_dir / "summary.json", summary)
    report_path = output_dir / "report.html"
    report_path.write_text(
        _render_report(summary=summary, metrics=metrics, audit=audit), encoding="utf-8"
    )

    artifacts = sorted(
        path
        for path in output_dir.rglob("*")
        if path.is_file() and path.name != "manifest.json"
    )
    artifact_hashes = {
        path.relative_to(output_dir).as_posix(): _file_sha256(path) for path in artifacts
    }
    manifest = {
        "schema_version": 1,
        "atlas_version": __version__,
        "duckdb_version": duckdb.__version__,
        "polars_version": pl.__version__,
        "run_id": run_id,
        "started_at": started.isoformat(),
        "as_of": as_of.isoformat(),
        "data_sha256": dataset.data_sha256,
        "core_fingerprint": core_fingerprint,
        "config": config.to_dict(),
        "strategy_registry": strategy_registry.to_dict(),
        "universe_contract": universe.to_dict(),
        "universe_contract_sha256": universe.contract_sha256,
        "exit_returns_sha256": (
            hashlib.sha256(exit_events.write_csv().encode("utf-8")).hexdigest()
            if exit_events is not None
            else None
        ),
        "capacity_config": capacity_config.to_dict(),
        "optimization_config": optimization_config.to_dict(),
        "execution_impact_config": execution_impact_config.to_dict(),
        "evidence_config": evidence_config.to_dict(),
        "evidence_contract_sha256": evidence_config.contract_sha256,
        "forward_validation_config": forward_config.to_dict(),
        "artifact_sha256": artifact_hashes,
        "live_trading": False,
    }
    _write_json(output_dir / "manifest.json", manifest)
    try:
        commit_forward_record(forward_validation)
    except ForwardValidationError as exc:
        raise QuantRunError(f"forward ledger commit failed: {exc}") from exc
    _record_run(
        warehouse_path,
        run_id=run_id,
        generated_at=started.isoformat(),
        as_of=as_of,
        data_sha256=dataset.data_sha256,
        core_fingerprint=core_fingerprint,
        config=config.to_dict(),
        summary=summary,
        audit=audit,
        artifact_dir=str(output_dir.relative_to(runtime_root)),
    )
    return QuantRunOutcome(run_id, output_dir, report_path, warehouse_path, summary)


def _audit_run(
    *,
    dataset: Any,
    config: Any,
    decisions: pl.DataFrame,
    backtest: PortfolioBacktest,
    deterministic_replay: bool,
    fold_count: int,
    fold_errors: list[str],
    baselines_present: bool,
    tournament: Any,
    universe: Any,
    capacity: CapacityResult,
    optimization: RobustOptimizationResult,
    optimized_backtest: PortfolioBacktest,
    execution_impact: ExecutionImpactResult,
    exit_events: pl.DataFrame | None,
    evidence: EvidenceResult,
    forward_validation: ForwardValidationResult,
) -> dict[str, object]:
    selected = decisions.filter(pl.col("selected"))
    temporal = decisions.select(
        (pl.col("feature_as_of_date") == pl.col("decision_date")).all().alias("feature_time"),
        (pl.col("effective_date") > pl.col("decision_date")).all().alias("next_execution"),
        (pl.col("return_start_date") > pl.col("effective_date")).all().alias("later_return"),
    ).row(0, named=True)
    sums = selected.group_by("decision_date").agg(pl.col("target_weight").sum().alias("weight"))
    cost_identity = backtest.equity.select(
        (
            (pl.col("net_return") - (pl.col("gross_return") - pl.col("transaction_cost")))
            .abs()
            .max()
            < 1e-12
        ).alias("ok")
    ).item()
    market_experiments = [
        experiment
        for experiment in tournament.experiments
        if not experiment.spec.requires_fundamentals
    ]
    fundamental_decisions = [
        experiment.decisions
        for experiment in tournament.experiments
        if experiment.spec.requires_fundamentals and not experiment.decisions.is_empty()
    ]
    if fundamental_decisions:
        fundamental_table = pl.concat(fundamental_decisions, how="vertical_relaxed")
        fundamental_temporal = fundamental_table.select(
            (
                (pl.col("fundamental_filed_date") < pl.col("decision_date"))
                & (pl.col("fundamental_available_date") <= pl.col("decision_date"))
            )
            .all()
            .alias("ok")
        ).item()
    else:
        fundamental_temporal = False
    if universe.backfilled_current_snapshot:
        universe_temporal = bool(
            decisions["universe_membership_evidence"].null_count() == 0
            and set(decisions["universe_membership_evidence"].unique().to_list())
            == {"backfilled_current_snapshot"}
        )
    else:
        universe_temporal = bool(
            decisions.select(
                (
                    pl.col("universe_valid_from").is_not_null()
                    & (pl.col("universe_valid_from") <= pl.col("decision_date"))
                    & (
                        pl.col("universe_valid_to").is_null()
                        | (pl.col("decision_date") <= pl.col("universe_valid_to"))
                    )
                )
                .all()
                .alias("ok")
            ).item()
        )
    covered_capacity = capacity.trades.filter(pl.col("status") == "complete")
    capacity_temporal = bool(
        not covered_capacity.is_empty()
        and covered_capacity.select(
            (
                (pl.col("adv_as_of_date") <= pl.col("decision_date"))
                & (pl.col("decision_date") < pl.col("execution_date"))
            )
            .all()
            .alias("ok")
        ).item()
    )
    capacity_coverage = (
        float(capacity.summary["coverage_fraction"].min())
        if not capacity.summary.is_empty()
        else 0.0
    )
    optimization_complete = optimization.diagnostics.filter(pl.col("status") == "complete")
    optimization_temporal = bool(
        not optimization_complete.is_empty()
        and optimization_complete.select(
            (pl.col("training_end") < pl.col("decision_date")).all().alias("ok")
        ).item()
        and optimization_complete["constraints_passed"].all()
    )
    optimized_cost_identity = bool(
        optimized_backtest.equity.select(
            (
                (
                    pl.col("net_return")
                    - (pl.col("gross_return") - pl.col("transaction_cost"))
                )
                .abs()
                .max()
                < 1e-12
            ).alias("ok")
        ).item()
    )
    impact_complete = execution_impact.trade_scenarios.filter(
        pl.col("status") == "complete"
    )
    execution_temporal = bool(
        not impact_complete.is_empty()
        and impact_complete.select(
            (
                (pl.col("market_state_as_of_date") <= pl.col("decision_date"))
                & (pl.col("decision_date") < pl.col("execution_date"))
            )
            .all()
            .alias("ok")
        ).item()
    )
    evidence_oos_integrity = bool(
        not evidence.oos_returns.is_empty()
        and set(evidence.oos_returns["sample_role"].unique().to_list())
        == {"out_of_sample_test"}
        and evidence.oos_returns["fold_id"].null_count() == 0
    )
    registration = evidence.payload["registration"]
    reality_check = evidence.payload["reality_check"]
    assert isinstance(registration, dict) and isinstance(reality_check, dict)
    registration_honest = bool(
        (
            registration["prospective"]
            and not registration["prior_exposure_to_results"]
        )
        or (
            not registration["prospective"]
            and registration["prior_exposure_to_results"]
            and registration["claim_status"] == "retrospective_diagnostic_only"
        )
    )
    observed_forward = forward_validation.evaluations.filter(
        pl.col("evaluation_start_date").is_not_null()
    )
    forward_temporal = bool(
        observed_forward.is_empty()
        or observed_forward.select(
            (
                pl.col("evaluation_start_date") > pl.col("issued_as_of")
            ).all().alias("ok")
        ).item()
    )
    expected_exit_keys = {
        (membership.symbol, membership.valid_to)
        for membership in universe.memberships
        if membership.valid_to is not None
    }
    supplied_exit_keys = (
        {
            (str(row[0]), row[1])
            for row in exit_events.select("symbol", "last_trade_date").iter_rows()
        }
        if exit_events is not None
        else set()
    )
    exit_coverage = bool(
        not universe.survivorship_controlled or expected_exit_keys == supplied_exit_keys
    )
    checks = [
        _check("feature_time", bool(temporal["feature_time"]), True, "features end at decision"),
        _check(
            "next_session_execution",
            bool(temporal["next_execution"] and temporal["later_return"]),
            True,
            "decision < execution < first attributable return",
        ),
        _check(
            "long_only",
            bool(selected["target_weight"].min() >= -1e-12),
            True,
            "all target weights are non-negative",
        ),
        _check(
            "max_weight",
            bool(selected["target_weight"].max() <= config.portfolio.max_weight + 1e-9),
            True,
            f"target weight cap is {config.portfolio.max_weight:.2%}",
        ),
        _check(
            "fully_invested",
            bool((sums["weight"] - 1.0).abs().max() < 1e-9),
            True,
            "selected target weights sum to one",
        ),
        _check(
            "cost_identity",
            bool(cost_identity),
            True,
            "net return equals gross return minus explicit cost",
        ),
        _check(
            "costs_nonnegative",
            bool(backtest.equity["transaction_cost"].min() >= 0),
            True,
            "commission and slippage assumptions are non-negative",
        ),
        _check(
            "purged_walk_forward",
            fold_count > 0 and not fold_errors,
            True,
            f"{fold_count} folds; errors={fold_errors}",
        ),
        _check(
            "deterministic_replay",
            deterministic_replay,
            True,
            "an in-memory replay produced identical tables",
        ),
        _check("baselines", baselines_present, True, "two equal-weight references are present"),
        _check(
            "strategy_tournament",
            len(tournament.experiments) >= 3
            and all(experiment.status == "complete" for experiment in market_experiments),
            True,
            (
                f"{len(tournament.experiments)} registered candidates use one temporal, "
                "execution and cost contract"
            ),
        ),
        _check(
            "no_automatic_winner",
            tournament.policy == "research_only_no_automatic_winner",
            True,
            "the tournament reports comparisons without selecting or recommending a winner",
        ),
        _check(
            "fundamental_point_in_time",
            bool(fundamental_temporal),
            False,
            (
                "all used SEC facts predate their decisions"
                if fundamental_temporal
                else "no complete fundamental strategy schedule was available"
            ),
        ),
        _check(
            "universe_membership_lineage",
            universe_temporal,
            True,
            (
                "current membership snapshot is explicitly marked as backfilled"
                if universe.backfilled_current_snapshot
                else "selected symbols are inside effective membership intervals"
            ),
        ),
        _check(
            "survivorship_control",
            bool(universe.survivorship_controlled and universe.delistings_included),
            False,
            (
                "historical membership and delistings are declared"
                if universe.survivorship_controlled
                else "current snapshot backfill remains a documented research limitation"
            ),
        ),
        _check(
            "verified_exit_return_coverage",
            exit_coverage,
            bool(universe.survivorship_controlled),
            (
                f"{len(supplied_exit_keys)}/{len(expected_exit_keys)} closed membership "
                "intervals have exact verified terminal returns"
                if universe.survivorship_controlled
                else "not claimed for the current-snapshot research universe"
            ),
        ),
        _check(
            "capacity_temporal_integrity",
            capacity_temporal,
            True,
            "liquidity inputs end no later than the decision and trades execute later",
        ),
        _check(
            "capacity_coverage",
            capacity_coverage >= 0.90,
            False,
            f"minimum ADV coverage across strategy/AUM scenarios is {capacity_coverage:.1%}",
        ),
        _check(
            "robust_optimization_oos",
            optimization.payload["status"] == "complete" and optimization_temporal,
            True,
            (
                f"{optimization_complete.height} rebalance decisions use only prior returns "
                "and pass asset, sector, liquidity and volatility constraints"
            ),
        ),
        _check(
            "robust_optimization_cost_identity",
            optimized_cost_identity,
            True,
            "optimized net return equals gross return minus explicit transaction cost",
        ),
        _check(
            "execution_impact_temporal_integrity",
            execution_temporal,
            True,
            "spread, volatility and ADV scenarios end by the decision date",
        ),
        _check(
            "intraday_impact_scenarios",
            execution_impact.payload["status"] == "complete"
            and execution_impact.bucket_schedule.height > 0
            and execution_impact.payload["orders_created"] == 0,
            True,
            (
                f"{execution_impact.bucket_schedule.height} scenario bucket rows model "
                "intraday liquidity without creating orders"
            ),
        ),
        _check(
            "statistical_evidence_oos_only",
            evidence_oos_integrity,
            True,
            "statistical evidence consumes only rows mapped to purged test folds",
        ),
        _check(
            "registration_disclosure",
            registration_honest,
            True,
            "retrospective result exposure is explicit and cannot become a prospective claim",
        ),
        _check(
            "multiple_testing_diagnostic",
            reality_check["status"] == "complete",
            False,
            "joint moving-block reality check reports the candidate family without selection",
        ),
        _check(
            "no_statistical_claim_or_selection",
            evidence.payload["statistical_significance_claim"] is None
            and evidence.payload["automatic_selection"] is None,
            True,
            "evidence diagnostics neither claim significance nor select a strategy",
        ),
        _check(
            "forward_ledger_chain",
            forward_validation.payload["chain_verified"] is True,
            True,
            "prospective records form a verified hash chain and same-day writes are idempotent",
        ),
        _check(
            "forward_evaluation_temporal_integrity",
            forward_temporal,
            True,
            "forward outcomes use sessions strictly after their issuance date",
        ),
        _check(
            "no_forward_promotion_or_orders",
            forward_validation.payload["automatic_promotion"] is None
            and forward_validation.payload["recommendation"] is None
            and forward_validation.payload["live_trading"] is False,
            True,
            "forward evidence cannot promote a strategy, recommend or send an order",
        ),
        _check(
            "mature_forward_evidence",
            int(forward_validation.payload["complete_evaluations"]) > 0,
            False,
            (
                f"{forward_validation.payload['complete_evaluations']} registered horizons "
                "have matured"
            ),
        ),
        _check(
            "availability_policy",
            set(dataset.prices["availability_policy"].unique().to_list()) == {"next_bar"},
            True,
            "all source rows use next_bar",
        ),
        _check("live_trading", True, True, "no broker adapter or order path is invoked"),
    ]
    blocking_passed = all(check["passed"] for check in checks if check["blocking"])
    limitations = [
        *(
            [
                (
                    "The universe contract currently backfills today's ten-company snapshot, so "
                    "survivorship and delisting bias remain uncontrolled until historical "
                    "membership records are ingested."
                )
            ]
            if not universe.survivorship_controlled
            else []
        ),
        (
            "Adjusted prices retain immutable source hashes and retrieval snapshots, but no "
            "pre-Atlas vendor vintages exist; historical revisions before collection cannot be "
            "reconstructed."
        ),
        (
            "Intraday liquidity is a declared U-shaped scenario curve rather than observed "
            "quotes; queue position, halts, auctions and fill uncertainty remain unobserved."
        ),
        (
            "The robust optimizer is a retrospective walk-forward diagnostic and is not an "
            "automatic strategy promotion or deployable portfolio recommendation."
        ),
        (
            "SEC filing dates enforce economic point-in-time availability, but Company Facts "
            "are reconstructed from the currently retrieved vendor snapshot rather than "
            "archived vendor vintages."
        ),
        (
            "The strategy registry is a controlled research comparison; no candidate is "
            "automatically promoted, recommended or connected to order execution."
        ),
        (
            "The current statistical cohort is retrospective and was declared after prior "
            "exposure to results; bootstrap, reality-check and deflated-Sharpe outputs are "
            "diagnostics rather than confirmatory evidence."
        ),
        (
            "The forward ledger is hash-chained and rewrite-evident, not tamper-proof; the first "
            "record has no matured horizon yet and needs later stored market sessions."
        ),
    ]
    return {
        "status": "complete" if blocking_passed else "failed",
        "research_ready": blocking_passed,
        "investment_ready": False,
        "blocking_checks_passed": blocking_passed,
        "checks": checks,
        "known_limitations": limitations,
        "warnings": [
            {
                "id": "survivorship_bias",
                "status": "resolved" if universe.survivorship_controlled else "open",
                "blocking": False,
            },
            {
                "id": "adjustment_vintage_bias",
                "status": "mitigated_with_immutable_current_snapshots",
                "blocking": False,
            },
            {
                "id": "market_impact_unmodeled",
                "status": "resolved_with_declared_intraday_scenarios",
                "blocking": False,
            },
            {
                "id": "fundamental_vendor_vintage_bias",
                "status": "open",
                "blocking": False,
            },
            {
                "id": "retrospective_experiment_cohort",
                "status": "open_diagnostic_only",
                "blocking": False,
            },
            {
                "id": "forward_evidence_pending",
                "status": (
                    "resolved"
                    if int(forward_validation.payload["complete_evaluations"]) > 0
                    else "open_waiting_for_future_sessions"
                ),
                "blocking": False,
            },
        ],
        "recommendation": None,
        "live_trading": False,
    }


def _load_exit_events(path: Path | None) -> pl.DataFrame | None:
    if path is None:
        return None
    if not path.is_file():
        raise QuantRunError(f"verified exit-return artifact does not exist: {path}")
    try:
        frame = pl.read_csv(
            path,
            try_parse_dates=True,
            schema_overrides={
                "symbol": pl.String,
                "price_source_hash": pl.String,
                "status": pl.String,
                "liquidation_policy": pl.String,
            },
        )
    except (OSError, pl.exceptions.PolarsError) as exc:
        raise QuantRunError(f"cannot read verified exit-return artifact {path}: {exc}") from exc
    required = {
        "symbol",
        "delisting_date",
        "last_trade_date",
        "previous_trade_date",
        "exit_adjusted_close",
        "previous_adjusted_close",
        "exit_return",
        "price_source_hash",
        "status",
        "liquidation_policy",
    }
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise QuantRunError(f"verified exit-return artifact is missing columns: {missing}")
    if frame.is_empty():
        raise QuantRunError("verified exit-return artifact is empty")
    try:
        frame = frame.with_columns(
            pl.col("symbol").cast(pl.String).str.strip_chars().str.to_uppercase(),
            *(pl.col(column).cast(pl.Date) for column in (
                "delisting_date",
                "last_trade_date",
                "previous_trade_date",
            )),
            pl.col("exit_adjusted_close").cast(pl.Float64),
            pl.col("previous_adjusted_close").cast(pl.Float64),
            pl.col("exit_return").cast(pl.Float64),
        )
    except pl.exceptions.PolarsError as exc:
        raise QuantRunError(f"verified exit-return artifact has invalid types: {exc}") from exc
    null_keys = frame.select(
        pl.any_horizontal(
            pl.col(column).is_null()
            for column in (
                "symbol",
                "delisting_date",
                "last_trade_date",
                "previous_trade_date",
                "exit_adjusted_close",
                "previous_adjusted_close",
                "exit_return",
                "price_source_hash",
                "status",
                "liquidation_policy",
            )
        ).any()
    ).item()
    if bool(null_keys):
        raise QuantRunError("verified exit-return artifact contains null contract fields")
    if set(frame["status"].unique().to_list()) != {"complete"}:
        raise QuantRunError("every verified exit-return row must have status=complete")
    if set(frame["liquidation_policy"].unique().to_list()) != {
        "last_verified_close_on_or_before_delisting"
    }:
        raise QuantRunError("verified exit-return artifact has an unsupported liquidation policy")
    invalid = frame.filter(
        (pl.col("previous_trade_date") >= pl.col("last_trade_date"))
        | (pl.col("last_trade_date") > pl.col("delisting_date"))
        | (pl.col("exit_adjusted_close") <= 0)
        | (pl.col("previous_adjusted_close") <= 0)
        | ~pl.col("exit_return").is_finite()
        | (pl.col("price_source_hash").str.len_chars() != 64)
        | (
            (
                pl.col("exit_adjusted_close") / pl.col("previous_adjusted_close") - 1.0
            )
            .sub(pl.col("exit_return"))
            .abs()
            > 1e-12
        )
    )
    if not invalid.is_empty():
        raise QuantRunError(
            f"verified exit-return artifact has {invalid.height} invalid or inconsistent rows"
        )
    duplicates = frame.group_by(["symbol", "last_trade_date"]).len().filter(
        pl.col("len") > 1
    )
    if not duplicates.is_empty():
        raise QuantRunError("verified exit-return artifact contains duplicate exit events")
    return frame.sort(["last_trade_date", "symbol"])


def _run_stress_tests(
    features: pl.DataFrame,
    decisions: pl.DataFrame,
    *,
    base_cost_bps: float,
    exit_events: pl.DataFrame | None = None,
) -> dict[str, object]:
    scenarios: dict[str, object] = {}
    for name, cost_bps in (
        ("zero_cost", 0.0),
        ("base_cost", base_cost_bps),
        ("double_cost", base_cost_bps * 2.0),
        ("high_friction_25bps", 25.0),
    ):
        result = run_portfolio_backtest(
            features,
            decisions,
            transaction_cost_bps=cost_bps,
            exit_events=exit_events,
        )
        summary = summarize_backtest(result.equity)
        scenarios[name] = {
            "transaction_cost_bps": cost_bps,
            "total_return": summary["total_return"],
            "cagr": summary["cagr"],
            "max_drawdown": summary["max_drawdown"],
        }
    latest = _latest_portfolio(decisions)
    weights = [float(row["target_weight"]) for row in latest.get("positions", [])]
    largest = max(weights, default=0.0)
    scenarios["instantaneous_shocks"] = {
        "largest_holding_minus_20pct": -0.20 * largest,
        "all_holdings_minus_10pct": -0.10 * sum(weights),
        "note": "Static first-order shocks; correlations, liquidity and recovery are not modeled.",
    }
    return scenarios


def _latest_portfolio(decisions: pl.DataFrame) -> dict[str, object]:
    selected = decisions.filter(pl.col("selected"))
    if selected.is_empty():
        return {"status": "unavailable", "positions": []}
    latest_date = selected["effective_date"].max()
    latest = selected.filter(pl.col("effective_date") == latest_date).sort(
        "target_weight", descending=True
    )
    first = latest.row(0, named=True)
    return {
        "status": "research_only",
        "decision_date": first["decision_date"].isoformat(),
        "effective_date": first["effective_date"].isoformat(),
        "return_start_date": first["return_start_date"].isoformat(),
        "positions": [
            {
                "symbol": row["symbol"],
                "target_weight": row["target_weight"],
                "factor_score": row["factor_score"],
                "score_rank": row["score_rank"],
            }
            for row in latest.select(
                "symbol", "target_weight", "factor_score", "score_rank"
            ).iter_rows(named=True)
        ],
        "recommendation": None,
        "live_trading": False,
    }


def _comparisons(metrics: dict[str, dict[str, object]]) -> dict[str, object]:
    factor = metrics["factor_momentum_low_volatility"]
    comparisons: dict[str, object] = {}
    for baseline in ("equal_weight_monthly", "equal_weight_buy_hold"):
        baseline_metrics = metrics[baseline]
        comparisons[baseline] = {
            "cagr_difference": float(factor["cagr"]) - float(baseline_metrics["cagr"]),
            "sharpe_difference": float(factor["sharpe_zero_risk_free"])
            - float(baseline_metrics["sharpe_zero_risk_free"]),
            "max_drawdown_difference": float(factor["max_drawdown"])
            - float(baseline_metrics["max_drawdown"]),
        }
    return comparisons


def _check(identifier: str, passed: bool, blocking: bool, detail: str) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "blocking": blocking, "detail": detail}


def _frames_sha256(*frames: pl.DataFrame) -> str:
    digest = hashlib.sha256()
    for frame in frames:
        digest.update(frame.write_csv().encode("utf-8"))
    return digest.hexdigest()


def _backtests_equal(first: PortfolioBacktest, second: PortfolioBacktest) -> bool:
    return (
        first.equity.equals(second.equity, null_equal=True)
        and first.trades.equals(second.trades, null_equal=True)
        and first.positions.equals(second.positions, null_equal=True)
    )


def _latest_quant_run_directory(runtime_root: Path) -> Path | None:
    root = runtime_root / "artifacts" / "quant"
    if not root.is_dir():
        return None
    candidates = sorted(
        (
            path
            for path in root.iterdir()
            if path.is_dir() and (path / "strategy_comparison.csv").is_file()
        ),
        reverse=True,
    )
    return candidates[0] if candidates else None


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def _record_run(
    warehouse_path: Path,
    *,
    run_id: str,
    generated_at: str,
    as_of: date,
    data_sha256: str,
    core_fingerprint: str,
    config: dict[str, object],
    summary: dict[str, object],
    audit: dict[str, object],
    artifact_dir: str,
) -> None:
    with duckdb.connect(str(warehouse_path)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS quant_runs (
                run_id VARCHAR PRIMARY KEY,
                generated_at TIMESTAMP NOT NULL,
                as_of_date DATE NOT NULL,
                status VARCHAR NOT NULL,
                data_sha256 VARCHAR NOT NULL,
                core_fingerprint VARCHAR NOT NULL,
                config_json JSON NOT NULL,
                summary_json JSON NOT NULL,
                audit_json JSON NOT NULL,
                artifact_dir VARCHAR NOT NULL,
                investment_ready BOOLEAN NOT NULL,
                live_trading BOOLEAN NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO quant_runs VALUES (
                ?, CAST(? AS TIMESTAMP), CAST(? AS DATE), ?, ?, ?, ?, ?, ?, ?, FALSE, FALSE
            )
            """,
            [
                run_id,
                generated_at,
                as_of.isoformat(),
                summary["status"],
                data_sha256,
                core_fingerprint,
                json.dumps(config, sort_keys=True),
                json.dumps(summary, sort_keys=True),
                json.dumps(audit, sort_keys=True),
                artifact_dir,
            ],
        )


def _render_report(
    *,
    summary: dict[str, object],
    metrics: dict[str, dict[str, object]],
    audit: dict[str, object],
) -> str:
    universe = summary["universe_contract"]
    capacity = summary["capacity"]
    evidence = summary["evidence"]
    forward = summary["forward_validation"]
    assert (
        isinstance(universe, dict)
        and isinstance(capacity, dict)
        and isinstance(evidence, dict)
        and isinstance(forward, dict)
    )
    metric_rows = "".join(
        "<tr>"
        f"<td>{html.escape(name)}</td>"
        f"<td>{float(values['cagr']):.2%}</td>"
        f"<td>{float(values['sharpe_zero_risk_free']):.2f}</td>"
        f"<td>{float(values['max_drawdown']):.2%}</td>"
        f"<td>{float(values['annualized_turnover']):.2f}x</td>"
        "</tr>"
        for name, values in metrics.items()
    )
    check_rows = "".join(
        "<tr>"
        f"<td>{html.escape(str(check['id']))}</td>"
        f"<td>{'PASS' if check['passed'] else 'FAIL'}</td>"
        f"<td>{html.escape(str(check['detail']))}</td>"
        "</tr>"
        for check in audit["checks"]
    )
    limitations = "".join(
        f"<li>{html.escape(str(item))}</li>" for item in audit["known_limitations"]
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Atlas v0.8 Research OS</title>
<style>
body{{font-family:system-ui;max-width:1100px;margin:40px auto;padding:0 20px;color:#172033}}
table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #d8deea;padding:8px;text-align:left}}
.warn{{background:#fff4d6;padding:14px;border-left:5px solid #d49a00}}
code{{background:#eef2f7;padding:2px 5px}}
</style>
</head><body><h1>Atlas v0.8 · Research Operations foundation</h1>
<p><strong>Status:</strong> {html.escape(str(summary["status"]))} · research ready:
{str(summary["research_ready"]).lower()} · investment ready: false · live trading: false</p>
<div class="warn"><strong>Research only.</strong> This report is not a recommendation and the
 universe and liquidity limitations prevent investable claims.</div>
<h2>Research contracts</h2>
<p>Universe mode <code>{html.escape(str(universe["membership_mode"]))}</code> · survivorship
controlled: <strong>{str(universe["survivorship_controlled"]).lower()}</strong> · capacity policy
<code>{html.escape(str(capacity["policy"]))}</code> · automatic AUM: none.</p>
<p>Evidence cohort <code>{html.escape(str(evidence["registration_status"]))}</code> · OOS folds
<strong>{int(evidence["oos_folds"])}</strong> · common OOS observations
<strong>{int(evidence["common_oos_observations"])}</strong> · confirmatory claim: none · automatic
selection: none.</p>
<p>Forward ledger records <strong>{int(forward["ledger_records"])}</strong> · matured horizons
<strong>{int(forward["complete_evaluations"])}</strong> · pending horizons
<strong>{int(forward["pending_evaluations"])}</strong> · automatic promotion: none.</p>
<h2>Performance under declared assumptions</h2><table><thead><tr><th>Strategy</th><th>CAGR</th>
<th>Sharpe (rf=0)</th><th>Max drawdown</th><th>Annual turnover</th></tr></thead>
<tbody>{metric_rows}</tbody></table>
<h2>Blocking audit</h2><table><thead><tr><th>Check</th><th>Result</th><th>Detail</th></tr></thead>
<tbody>{check_rows}</tbody></table><h2>Known limitations</h2><ul>{limitations}</ul>
<p>Run <code>{html.escape(str(summary["run_id"]))}</code>; cutoff
<code>{html.escape(str(summary["as_of"]))}</code>; explicit cost
<code>{float(summary["transaction_cost_bps"]):.1f} bps</code>.</p></body></html>"""
