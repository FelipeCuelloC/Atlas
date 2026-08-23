from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest

from atlas_finance.quant.execution_impact import (
    EXECUTION_POLICY,
    ExecutionImpactConfig,
    ExecutionImpactError,
    ImpactScenario,
    IntradayBucket,
    analyze_execution_impact,
)


def _config() -> ExecutionImpactConfig:
    return ExecutionImpactConfig(
        schema_version=1,
        policy=EXECUTION_POLICY,
        trailing_sessions=5,
        minimum_observations=3,
        participation_limit=0.01,
        base_spread_bps=2.0,
        minimum_spread_bps=0.5,
        maximum_spread_bps=20.0,
        volatility_spread_multiplier=0.03,
        square_root_impact_coefficient=0.10,
        timing_risk_coefficient=0.15,
        aum_scenarios_usd=(100_000.0, 1_000_000.0),
        intraday_buckets=(
            IntradayBucket("open", 0.40, 0.25),
            IntradayBucket("midday", 0.20, 0.25),
            IntradayBucket("afternoon", 0.40, 0.50),
        ),
        scenarios=(
            ImpactScenario("base", 1.0, 1.0, 1.0),
            ImpactScenario("stress", 0.5, 2.0, 1.5),
        ),
    )


def _features(*, future_volume: int = 1_000_000) -> pl.DataFrame:
    start = date(2026, 1, 1)
    returns = [None, 0.01, -0.01, 0.015, -0.005, 0.01, -0.01, 0.01]
    return pl.DataFrame(
        {
            "date": [start + timedelta(days=index) for index in range(8)],
            "symbol": ["AAA"] * 8,
            "raw_close": [10.0] * 8,
            "volume": [1_000_000] * 7 + [future_volume],
            "asset_return": returns,
        }
    )


def _trades() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "date": [date(2026, 1, 7)],
            "decision_date": [date(2026, 1, 6)],
            "symbol": ["AAA"],
            "weight_delta": [0.20],
        }
    )


def test_execution_impact_models_spread_sqrt_impact_and_intraday_buckets() -> None:
    result = analyze_execution_impact(
        _features(), trades_by_strategy={"factor": _trades()}, config=_config()
    )

    assert result.payload["status"] == "complete"
    assert result.payload["orders_created"] == 0
    assert result.trade_scenarios.height == 4
    assert result.bucket_schedule.height == 12
    assert not result.bucket_schedule["observed_intraday_data"].any()
    grouped = result.bucket_schedule.group_by(
        ["strategy_id", "scenario_id", "aum_usd", "symbol"]
    ).agg(pl.col("scheduled_notional_usd").sum().alias("scheduled"))
    expected = {100_000.0: 20_000.0, 1_000_000.0: 200_000.0}
    assert all(
        row["scheduled"] == pytest.approx(expected[row["aum_usd"]])
        for row in grouped.iter_rows(named=True)
    )
    costs = {
        row["scenario_id"]: row["mean_expected_cost_bps"]
        for row in result.summary.filter(pl.col("aum_usd") == 100_000.0).iter_rows(
            named=True
        )
    }
    assert costs["stress"] > costs["base"]


def test_future_volume_does_not_change_prior_execution_estimate() -> None:
    first = analyze_execution_impact(
        _features(future_volume=1),
        trades_by_strategy={"factor": _trades()},
        config=_config(),
    )
    second = analyze_execution_impact(
        _features(future_volume=1_000_000_000),
        trades_by_strategy={"factor": _trades()},
        config=_config(),
    )

    columns = [
        "strategy_id",
        "scenario_id",
        "aum_usd",
        "symbol",
        "trailing_adv_usd",
        "trailing_volatility",
        "expected_cost_bps",
    ]
    assert first.trade_scenarios.select(columns).equals(second.trade_scenarios.select(columns))
    assert (
        first.trade_scenarios["market_state_as_of_date"]
        <= first.trade_scenarios["decision_date"]
    ).all()


def test_execution_impact_rejects_invalid_intraday_curve() -> None:
    config = _config()
    invalid = ExecutionImpactConfig(
        **{
            **config.__dict__,
            "intraday_buckets": (IntradayBucket("all_day", 0.8, 1.0),),
        }
    )

    with pytest.raises(ExecutionImpactError, match="volume_fraction"):
        analyze_execution_impact(
            _features(), trades_by_strategy={"factor": _trades()}, config=invalid
        )
