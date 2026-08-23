from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import polars as pl

EXECUTION_POLICY = "research_only_scenario_impact_no_orders"


class ExecutionImpactError(ValueError):
    """Raised when execution-impact assumptions or inputs are incomplete."""


@dataclass(frozen=True)
class IntradayBucket:
    bucket_id: str
    volume_fraction: float
    execution_fraction: float


@dataclass(frozen=True)
class ImpactScenario:
    scenario_id: str
    liquidity_multiplier: float
    spread_multiplier: float
    impact_multiplier: float


@dataclass(frozen=True)
class ExecutionImpactConfig:
    schema_version: int
    policy: str
    trailing_sessions: int
    minimum_observations: int
    participation_limit: float
    base_spread_bps: float
    minimum_spread_bps: float
    maximum_spread_bps: float
    volatility_spread_multiplier: float
    square_root_impact_coefficient: float
    timing_risk_coefficient: float
    aum_scenarios_usd: tuple[float, ...]
    intraday_buckets: tuple[IntradayBucket, ...]
    scenarios: tuple[ImpactScenario, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExecutionImpactResult:
    trade_scenarios: pl.DataFrame
    bucket_schedule: pl.DataFrame
    summary: pl.DataFrame
    payload: dict[str, object]


def load_execution_impact_config(path: Path) -> ExecutionImpactConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        config = ExecutionImpactConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            trailing_sessions=int(payload["trailing_sessions"]),
            minimum_observations=int(payload["minimum_observations"]),
            participation_limit=float(payload["participation_limit"]),
            base_spread_bps=float(payload["base_spread_bps"]),
            minimum_spread_bps=float(payload["minimum_spread_bps"]),
            maximum_spread_bps=float(payload["maximum_spread_bps"]),
            volatility_spread_multiplier=float(payload["volatility_spread_multiplier"]),
            square_root_impact_coefficient=float(payload["square_root_impact_coefficient"]),
            timing_risk_coefficient=float(payload["timing_risk_coefficient"]),
            aum_scenarios_usd=tuple(float(value) for value in payload["aum_scenarios_usd"]),
            intraday_buckets=tuple(
                IntradayBucket(
                    bucket_id=str(item["bucket_id"]),
                    volume_fraction=float(item["volume_fraction"]),
                    execution_fraction=float(item["execution_fraction"]),
                )
                for item in payload["intraday_buckets"]
            ),
            scenarios=tuple(
                ImpactScenario(
                    scenario_id=str(item["scenario_id"]),
                    liquidity_multiplier=float(item["liquidity_multiplier"]),
                    spread_multiplier=float(item["spread_multiplier"]),
                    impact_multiplier=float(item["impact_multiplier"]),
                )
                for item in payload["scenarios"]
            ),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ExecutionImpactError(f"invalid execution impact config {path}: {exc}") from exc
    _validate_config(config)
    return config


def analyze_execution_impact(
    features: pl.DataFrame,
    *,
    trades_by_strategy: dict[str, pl.DataFrame],
    config: ExecutionImpactConfig,
) -> ExecutionImpactResult:
    _validate_config(config)
    _validate_features(features)
    liquidity = _trailing_market_state(features, config=config)
    trade_rows: list[dict[str, object]] = []
    bucket_rows: list[dict[str, object]] = []
    for strategy_id in sorted(trades_by_strategy):
        trades = trades_by_strategy[strategy_id]
        _validate_trades(trades, strategy_id=strategy_id)
        for trade in trades.iter_rows(named=True):
            state = liquidity.filter(
                (pl.col("symbol") == str(trade["symbol"]))
                & (pl.col("decision_date") == trade["decision_date"])
            )
            if state.height != 1:
                raise ExecutionImpactError(
                    f"missing causal market state for {trade['symbol']} on {trade['decision_date']}"
                )
            market = state.row(0, named=True)
            for aum_usd in config.aum_scenarios_usd:
                for scenario in config.scenarios:
                    trade_row, buckets = _analyze_trade(
                        trade,
                        market,
                        strategy_id=strategy_id,
                        aum_usd=aum_usd,
                        scenario=scenario,
                        config=config,
                    )
                    trade_rows.append(trade_row)
                    bucket_rows.extend(buckets)
    trade_scenarios = (
        pl.DataFrame(trade_rows, strict=False, infer_schema_length=None)
        if trade_rows
        else pl.DataFrame()
    )
    bucket_schedule = (
        pl.DataFrame(bucket_rows, strict=False, infer_schema_length=None)
        if bucket_rows
        else pl.DataFrame()
    )
    summary = _summarize(trade_scenarios)
    coverage = (
        float((trade_scenarios["status"] == "complete").sum()) / trade_scenarios.height
        if not trade_scenarios.is_empty()
        else 0.0
    )
    payload: dict[str, object] = {
        "schema_version": 1,
        "status": "complete" if coverage == 1.0 else "partial",
        "policy": config.policy,
        "assumptions": config.to_dict(),
        "trade_scenarios": trade_scenarios.height,
        "intraday_bucket_rows": bucket_schedule.height,
        "coverage_fraction": coverage,
        "temporal_rule": "ADV and volatility end at decision_date; execution occurs later",
        "model_scope": (
            "deterministic intraday scenario curve and square-root impact; not observed quotes"
        ),
        "known_limitations": [
            "Intraday volume fractions are declared scenarios, not a paid tick-data feed.",
            "The square-root impact model is a diagnostic approximation, not a fill predictor.",
            (
                "Queue priority, limit-order fills, halts and opening/closing auctions "
                "are not observed."
            ),
        ],
        "broker_connected": False,
        "orders_created": 0,
        "automatic_execution": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    return ExecutionImpactResult(trade_scenarios, bucket_schedule, summary, payload)


def _analyze_trade(
    trade: dict[str, object],
    market: dict[str, object],
    *,
    strategy_id: str,
    aum_usd: float,
    scenario: ImpactScenario,
    config: ExecutionImpactConfig,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    notional = abs(float(trade["weight_delta"])) * aum_usd
    adv = float(market["trailing_adv_usd"]) * scenario.liquidity_multiplier
    volatility = float(market["trailing_volatility"])
    participation = notional / adv if adv > 0 else None
    raw_spread = (
        config.base_spread_bps
        + volatility * 10_000.0 * config.volatility_spread_multiplier
    )
    spread = min(config.maximum_spread_bps, max(config.minimum_spread_bps, raw_spread))
    spread *= scenario.spread_multiplier
    impact = (
        volatility
        * 10_000.0
        * config.square_root_impact_coefficient
        * scenario.impact_multiplier
        * math.sqrt(participation)
        if participation is not None
        else None
    )
    expected_cost_bps = spread / 2.0 + impact if impact is not None else None
    timing_risk_bps = (
        volatility
        * 10_000.0
        * config.timing_risk_coefficient
        * math.sqrt(sum(bucket.execution_fraction**2 for bucket in config.intraday_buckets))
    )
    status = "complete" if participation is not None else "insufficient_liquidity"
    breach = bool(
        participation is not None and participation > config.participation_limit
    )
    common = {
        "strategy_id": strategy_id,
        "scenario_id": scenario.scenario_id,
        "aum_usd": aum_usd,
        "decision_date": trade["decision_date"],
        "execution_date": trade["date"],
        "symbol": str(trade["symbol"]),
        "side": "buy" if float(trade["weight_delta"]) > 0 else "sell",
        "weight_delta": float(trade["weight_delta"]),
        "trade_notional_usd": notional,
        "market_state_as_of_date": market["market_state_as_of_date"],
        "market_state_observations": market["market_state_observations"],
        "trailing_adv_usd": adv,
        "trailing_volatility": volatility,
        "participation_rate": participation,
        "participation_limit": config.participation_limit,
        "participation_breach": breach,
        "estimated_full_spread_bps": spread,
        "estimated_impact_bps": impact,
        "expected_cost_bps": expected_cost_bps,
        "expected_cost_usd": (
            notional * expected_cost_bps / 10_000.0
            if expected_cost_bps is not None
            else None
        ),
        "timing_risk_bps": timing_risk_bps,
        "status": status,
        "recommendation": None,
    }
    buckets: list[dict[str, object]] = []
    for bucket in config.intraday_buckets:
        bucket_volume = adv * bucket.volume_fraction
        bucket_notional = notional * bucket.execution_fraction
        bucket_participation = bucket_notional / bucket_volume if bucket_volume > 0 else None
        bucket_impact = (
            volatility
            * 10_000.0
            * config.square_root_impact_coefficient
            * scenario.impact_multiplier
            * math.sqrt(bucket_participation)
            if bucket_participation is not None
            else None
        )
        buckets.append(
            {
                "strategy_id": strategy_id,
                "scenario_id": scenario.scenario_id,
                "aum_usd": aum_usd,
                "decision_date": trade["decision_date"],
                "execution_date": trade["date"],
                "symbol": str(trade["symbol"]),
                "bucket_id": bucket.bucket_id,
                "volume_fraction": bucket.volume_fraction,
                "execution_fraction": bucket.execution_fraction,
                "estimated_bucket_volume_usd": bucket_volume,
                "scheduled_notional_usd": bucket_notional,
                "bucket_participation_rate": bucket_participation,
                "estimated_bucket_impact_bps": bucket_impact,
                "estimated_bucket_cost_bps": (
                    spread / 2.0 + bucket_impact if bucket_impact is not None else None
                ),
                "participation_breach": bool(
                    bucket_participation is not None
                    and bucket_participation > config.participation_limit
                ),
                "observed_intraday_data": False,
                "orders_created": 0,
            }
        )
    return common, buckets


def _trailing_market_state(
    features: pl.DataFrame, *, config: ExecutionImpactConfig
) -> pl.DataFrame:
    return (
        features.sort(["symbol", "date"])
        .with_columns(
            (pl.col("raw_close") * pl.col("volume")).alias("dollar_volume")
        )
        .with_columns(
            pl.col("dollar_volume")
            .rolling_mean(
                window_size=config.trailing_sessions,
                min_samples=config.minimum_observations,
            )
            .over("symbol")
            .alias("trailing_adv_usd"),
            pl.col("asset_return")
            .rolling_std(
                window_size=config.trailing_sessions,
                min_samples=config.minimum_observations,
            )
            .over("symbol")
            .alias("trailing_volatility"),
            pl.col("date").cum_count().over("symbol").alias("market_state_observations"),
        )
        .with_columns(pl.col("date").alias("market_state_as_of_date"))
        .select(
            "symbol",
            pl.col("date").alias("decision_date"),
            "market_state_as_of_date",
            "market_state_observations",
            "trailing_adv_usd",
            "trailing_volatility",
        )
        .filter(
            (pl.col("trailing_adv_usd") > 0)
            & pl.col("trailing_volatility").is_not_null()
            & (pl.col("trailing_volatility") > 0)
        )
    )


def _summarize(trades: pl.DataFrame) -> pl.DataFrame:
    if trades.is_empty():
        return pl.DataFrame()
    return (
        trades.group_by(["strategy_id", "scenario_id", "aum_usd"])
        .agg(
            pl.len().alias("trade_rows"),
            pl.col("trade_notional_usd").sum().alias("total_notional_usd"),
            pl.col("expected_cost_usd").sum().alias("expected_cost_usd"),
            pl.col("expected_cost_bps").mean().alias("mean_expected_cost_bps"),
            pl.col("expected_cost_bps").max().alias("maximum_expected_cost_bps"),
            pl.col("participation_rate").quantile(0.95).alias("p95_participation_rate"),
            pl.col("participation_rate").max().alias("maximum_participation_rate"),
            pl.col("participation_breach").sum().alias("breach_rows"),
        )
        .with_columns(
            (pl.col("breach_rows") / pl.col("trade_rows")).alias("breach_fraction"),
            pl.lit(None).cast(pl.String).alias("recommendation"),
        )
        .sort(["strategy_id", "scenario_id", "aum_usd"])
    )


def _validate_config(config: ExecutionImpactConfig) -> None:
    if config.schema_version != 1:
        raise ExecutionImpactError("only execution impact schema_version 1 is supported")
    if config.policy != EXECUTION_POLICY:
        raise ExecutionImpactError(f"policy must be {EXECUTION_POLICY}")
    if config.trailing_sessions < 2 or not (
        2 <= config.minimum_observations <= config.trailing_sessions
    ):
        raise ExecutionImpactError("trailing execution windows are invalid")
    if not 0 < config.participation_limit <= 0.25:
        raise ExecutionImpactError("participation_limit must be in (0, 0.25]")
    if not 0 <= config.minimum_spread_bps <= config.base_spread_bps:
        raise ExecutionImpactError("minimum and base spreads are inconsistent")
    if config.maximum_spread_bps < config.base_spread_bps:
        raise ExecutionImpactError("maximum spread is below the base spread")
    if any(
        value < 0
        for value in (
            config.volatility_spread_multiplier,
            config.square_root_impact_coefficient,
            config.timing_risk_coefficient,
        )
    ):
        raise ExecutionImpactError("impact coefficients cannot be negative")
    if not config.aum_scenarios_usd or any(value <= 0 for value in config.aum_scenarios_usd):
        raise ExecutionImpactError("AUM scenarios must be positive")
    if not config.intraday_buckets:
        raise ExecutionImpactError("intraday bucket curve is required")
    for field in ("volume_fraction", "execution_fraction"):
        total = sum(getattr(bucket, field) for bucket in config.intraday_buckets)
        if abs(total - 1.0) > 1e-9:
            raise ExecutionImpactError(f"intraday {field} values must sum to one")
    if any(
        bucket.volume_fraction <= 0 or bucket.execution_fraction < 0
        for bucket in config.intraday_buckets
    ):
        raise ExecutionImpactError("intraday fractions are invalid")
    if not config.scenarios or any(
        scenario.liquidity_multiplier <= 0
        or scenario.spread_multiplier <= 0
        or scenario.impact_multiplier <= 0
        for scenario in config.scenarios
    ):
        raise ExecutionImpactError("execution scenarios require positive multipliers")


def _validate_features(features: pl.DataFrame) -> None:
    required = {"date", "symbol", "raw_close", "volume", "asset_return"}
    missing = sorted(required.difference(features.columns))
    if missing:
        raise ExecutionImpactError(f"execution features are missing columns: {missing}")


def _validate_trades(trades: pl.DataFrame, *, strategy_id: str) -> None:
    required = {"date", "decision_date", "symbol", "weight_delta"}
    missing = sorted(required.difference(trades.columns))
    if missing:
        raise ExecutionImpactError(f"strategy {strategy_id} trades are missing: {missing}")
    if trades.filter(pl.col("date") <= pl.col("decision_date")).height:
        raise ExecutionImpactError(f"strategy {strategy_id} contains non-causal executions")
