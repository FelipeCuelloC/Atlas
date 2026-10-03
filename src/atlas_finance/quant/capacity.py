from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import polars as pl

from atlas_finance.quant.backtest import run_portfolio_backtest
from atlas_finance.quant.metrics import summarize_backtest

CAPACITY_POLICY = "research_only_no_automatic_aum"


class CapacityConfigError(ValueError):
    """Raised when capacity or friction assumptions are unsafe or inconsistent."""


@dataclass(frozen=True)
class CapacityConfig:
    schema_version: int
    policy: str
    trailing_adv_sessions: int
    minimum_adv_observations: int
    participation_limit: float
    aum_scenarios_usd: tuple[float, ...]
    cost_scenarios_bps: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CapacityResult:
    trades: pl.DataFrame
    summary: pl.DataFrame
    payload: dict[str, object]


def load_capacity_config(path: Path) -> CapacityConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        config = CapacityConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            trailing_adv_sessions=int(payload["trailing_adv_sessions"]),
            minimum_adv_observations=int(payload["minimum_adv_observations"]),
            participation_limit=float(payload["participation_limit"]),
            aum_scenarios_usd=tuple(float(value) for value in payload["aum_scenarios_usd"]),
            cost_scenarios_bps=tuple(float(value) for value in payload["cost_scenarios_bps"]),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise CapacityConfigError(f"invalid capacity config {path}: {exc}") from exc
    _validate_config(config)
    return config


def analyze_capacity(
    features: pl.DataFrame,
    *,
    trades_by_strategy: dict[str, pl.DataFrame],
    config: CapacityConfig,
) -> CapacityResult:
    _validate_feature_columns(features)
    liquidity = _trailing_liquidity(features, config=config)
    trade_frames: list[pl.DataFrame] = []
    summary_rows: list[dict[str, object]] = []
    for strategy_id in sorted(trades_by_strategy):
        trades = trades_by_strategy[strategy_id]
        _validate_trade_columns(trades, strategy_id=strategy_id)
        base = (
            trades.with_columns(pl.lit(strategy_id).alias("strategy_id"))
            .rename({"date": "execution_date"})
            .join(liquidity, on=["symbol", "decision_date"], how="left")
        )
        for aum_usd in config.aum_scenarios_usd:
            scenario = (
                base.with_columns(
                    pl.lit(aum_usd).alias("aum_usd"),
                    (pl.col("weight_delta").abs() * aum_usd).alias("trade_notional_usd"),
                    pl.lit(config.participation_limit).alias("participation_limit"),
                )
                .with_columns(
                    (pl.col("trade_notional_usd") / pl.col("trailing_adv_usd")).alias(
                        "participation_rate"
                    ),
                    (
                        pl.col("trailing_adv_usd")
                        * config.participation_limit
                        / pl.col("weight_delta").abs()
                    ).alias("implied_aum_at_limit_usd"),
                )
                .with_columns(
                    pl.when(pl.col("trailing_adv_usd").is_null())
                    .then(pl.lit("insufficient_adv"))
                    .otherwise(pl.lit("complete"))
                    .alias("status"),
                    (pl.col("participation_rate") > config.participation_limit)
                    .fill_null(False)
                    .alias("participation_breach"),
                )
                .select(
                    "strategy_id",
                    "aum_usd",
                    "decision_date",
                    "execution_date",
                    "symbol",
                    "weight_delta",
                    "trade_notional_usd",
                    "adv_as_of_date",
                    "adv_observations",
                    "trailing_adv_usd",
                    "participation_rate",
                    "participation_limit",
                    "participation_breach",
                    "implied_aum_at_limit_usd",
                    "status",
                )
            )
            trade_frames.append(scenario)
            summary_rows.append(
                _summarize_scenario(
                    scenario,
                    strategy_id=strategy_id,
                    aum_usd=aum_usd,
                    participation_limit=config.participation_limit,
                )
            )
    trades = pl.concat(trade_frames, how="vertical_relaxed") if trade_frames else _empty_trades()
    summary = (
        pl.DataFrame(summary_rows, strict=False, infer_schema_length=None)
        if summary_rows
        else _empty_summary()
    )
    complete_rows = (
        summary.filter(pl.col("status") == "complete") if not summary.is_empty() else summary
    )
    payload: dict[str, object] = {
        "schema_version": 1,
        "status": (
            "complete"
            if not summary.is_empty() and summary["coverage_fraction"].min() == 1.0
            else "partial"
        ),
        "policy": config.policy,
        "assumptions": config.to_dict(),
        "strategy_scenarios": summary.height,
        "fully_covered_scenarios": complete_rows.height,
        "temporal_rule": "ADV uses raw close times reported volume through decision_date only",
        "automatic_aum": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
        "known_limitations": [
            (
                "The proxy uses daily average dollar volume and cannot model intraday "
                "liquidity, spread, queue position or market impact."
            ),
            "AUM scenarios are diagnostics, not deployable capital recommendations.",
            (
                "Raw close times reported volume assumes USD-listed instruments and the "
                "provider's current historical volume view."
            ),
        ],
    }
    return CapacityResult(trades=trades, summary=summary, payload=payload)


def run_cost_robustness(
    features: pl.DataFrame,
    *,
    decisions_by_strategy: dict[str, pl.DataFrame],
    cost_scenarios_bps: tuple[float, ...],
    base_cost_bps: float,
    exit_events: pl.DataFrame | None = None,
) -> pl.DataFrame:
    if any(value < 0 for value in cost_scenarios_bps):
        raise CapacityConfigError("cost scenarios cannot be negative")
    scenario_costs = tuple(sorted(set((*cost_scenarios_bps, float(base_cost_bps)))))
    rows: list[dict[str, object]] = []
    for strategy_id in sorted(decisions_by_strategy):
        decisions = decisions_by_strategy[strategy_id]
        if decisions.is_empty():
            continue
        metrics_by_cost: dict[float, dict[str, object]] = {}
        for cost_bps in scenario_costs:
            backtest = run_portfolio_backtest(
                features,
                decisions,
                transaction_cost_bps=cost_bps,
                exit_events=exit_events,
            )
            metrics_by_cost[cost_bps] = summarize_backtest(backtest.equity)
        base = metrics_by_cost[float(base_cost_bps)]
        for cost_bps in scenario_costs:
            metrics = metrics_by_cost[cost_bps]
            rows.append(
                {
                    "strategy_id": strategy_id,
                    "scenario_id": _cost_scenario_id(cost_bps, base_cost_bps),
                    "transaction_cost_bps": cost_bps,
                    "is_base_cost": abs(cost_bps - base_cost_bps) < 1e-12,
                    "observations": metrics.get("observations"),
                    "cagr": metrics.get("cagr"),
                    "sharpe_zero_risk_free": metrics.get("sharpe_zero_risk_free"),
                    "max_drawdown": metrics.get("max_drawdown"),
                    "annualized_turnover": metrics.get("annualized_turnover"),
                    "cagr_delta_vs_base": float(metrics["cagr"]) - float(base["cagr"]),
                    "sharpe_delta_vs_base": float(metrics["sharpe_zero_risk_free"])
                    - float(base["sharpe_zero_risk_free"]),
                    "automatic_selection": None,
                    "recommendation": None,
                }
            )
    return pl.DataFrame(rows, strict=False, infer_schema_length=None) if rows else pl.DataFrame()


def _trailing_liquidity(features: pl.DataFrame, *, config: CapacityConfig) -> pl.DataFrame:
    return (
        features.sort(["symbol", "date"])
        .with_columns(
            (pl.col("raw_close") * pl.col("volume")).alias("dollar_volume"),
            pl.col("date").cum_count().over("symbol").alias("adv_observations"),
        )
        .with_columns(
            pl.col("dollar_volume")
            .rolling_mean(
                window_size=config.trailing_adv_sessions,
                min_samples=config.minimum_adv_observations,
            )
            .over("symbol")
            .alias("trailing_adv_usd"),
            pl.col("date").alias("adv_as_of_date"),
        )
        .with_columns(
            pl.when(pl.col("trailing_adv_usd") > 0)
            .then(pl.col("trailing_adv_usd"))
            .otherwise(None)
            .alias("trailing_adv_usd")
        )
        .select(
            "symbol",
            pl.col("date").alias("decision_date"),
            "adv_as_of_date",
            "adv_observations",
            "trailing_adv_usd",
        )
    )


def _summarize_scenario(
    trades: pl.DataFrame,
    *,
    strategy_id: str,
    aum_usd: float,
    participation_limit: float,
) -> dict[str, object]:
    covered = trades.filter(pl.col("status") == "complete")
    total = trades.height
    coverage = covered.height / total if total else 0.0
    participation = covered["participation_rate"] if not covered.is_empty() else None
    implied = covered["implied_aum_at_limit_usd"] if not covered.is_empty() else None
    breaches = int(covered["participation_breach"].sum()) if not covered.is_empty() else 0
    return {
        "strategy_id": strategy_id,
        "aum_usd": aum_usd,
        "status": (
            "complete"
            if total and coverage == 1.0
            else "partial"
            if covered.height
            else "insufficient_data"
        ),
        "trade_rows": total,
        "covered_trade_rows": covered.height,
        "coverage_fraction": coverage,
        "participation_limit": participation_limit,
        "p95_participation_rate": (
            float(participation.quantile(0.95, interpolation="nearest"))
            if participation is not None
            else None
        ),
        "max_participation_rate": float(participation.max()) if participation is not None else None,
        "breach_rows": breaches,
        "breach_fraction": breaches / covered.height if covered.height else None,
        "minimum_implied_aum_at_limit_usd": float(implied.min()) if implied is not None else None,
        "recommendation": None,
    }


def _validate_config(config: CapacityConfig) -> None:
    if config.schema_version != 1:
        raise CapacityConfigError("only capacity schema_version 1 is supported")
    if config.policy != CAPACITY_POLICY:
        raise CapacityConfigError(f"policy must be {CAPACITY_POLICY}")
    if config.trailing_adv_sessions < 2:
        raise CapacityConfigError("trailing_adv_sessions must be at least two")
    if not 1 <= config.minimum_adv_observations <= config.trailing_adv_sessions:
        raise CapacityConfigError("minimum_adv_observations must fit the ADV window")
    if not 0 < config.participation_limit <= 0.25:
        raise CapacityConfigError("participation_limit must be in (0, 0.25]")
    if not config.aum_scenarios_usd or any(value <= 0 for value in config.aum_scenarios_usd):
        raise CapacityConfigError("AUM scenarios must be positive")
    if len(set(config.aum_scenarios_usd)) != len(config.aum_scenarios_usd):
        raise CapacityConfigError("AUM scenarios must be unique")
    if not config.cost_scenarios_bps or any(value < 0 for value in config.cost_scenarios_bps):
        raise CapacityConfigError("cost scenarios must be non-negative")


def _validate_feature_columns(features: pl.DataFrame) -> None:
    missing = sorted({"date", "symbol", "raw_close", "volume"}.difference(features.columns))
    if missing:
        raise CapacityConfigError(f"capacity features are missing columns: {missing}")
    if features.filter((pl.col("raw_close") <= 0) | (pl.col("volume") < 0)).height:
        raise CapacityConfigError("capacity requires positive closes and non-negative volume")


def _validate_trade_columns(trades: pl.DataFrame, *, strategy_id: str) -> None:
    missing = sorted({"date", "decision_date", "symbol", "weight_delta"}.difference(trades.columns))
    if missing:
        raise CapacityConfigError(f"strategy {strategy_id} trades are missing columns: {missing}")
    if not trades.is_empty() and trades.filter(pl.col("date") <= pl.col("decision_date")).height:
        raise CapacityConfigError(f"strategy {strategy_id} has non-causal trade dates")


def _cost_scenario_id(cost_bps: float, base_cost_bps: float) -> str:
    if abs(cost_bps - base_cost_bps) < 1e-12:
        return "base_cost"
    return f"cost_{cost_bps:g}bps"


def _empty_trades() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            "strategy_id": pl.String,
            "aum_usd": pl.Float64,
            "decision_date": pl.Date,
            "execution_date": pl.Date,
            "symbol": pl.String,
            "weight_delta": pl.Float64,
            "trade_notional_usd": pl.Float64,
            "adv_as_of_date": pl.Date,
            "adv_observations": pl.UInt32,
            "trailing_adv_usd": pl.Float64,
            "participation_rate": pl.Float64,
            "participation_limit": pl.Float64,
            "participation_breach": pl.Boolean,
            "implied_aum_at_limit_usd": pl.Float64,
            "status": pl.String,
        }
    )


def _empty_summary() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            "strategy_id": pl.String,
            "aum_usd": pl.Float64,
            "status": pl.String,
            "trade_rows": pl.Int64,
            "covered_trade_rows": pl.Int64,
            "coverage_fraction": pl.Float64,
            "participation_limit": pl.Float64,
            "p95_participation_rate": pl.Float64,
            "max_participation_rate": pl.Float64,
            "breach_rows": pl.Int64,
            "breach_fraction": pl.Float64,
            "minimum_implied_aum_at_limit_usd": pl.Float64,
            "recommendation": pl.String,
        }
    )
