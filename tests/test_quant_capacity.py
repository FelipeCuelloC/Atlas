from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from atlas_finance.quant.capacity import (
    CapacityConfig,
    CapacityConfigError,
    analyze_capacity,
    load_capacity_config,
    run_cost_robustness,
)


def _config() -> CapacityConfig:
    return CapacityConfig(
        schema_version=1,
        policy="research_only_no_automatic_aum",
        trailing_adv_sessions=3,
        minimum_adv_observations=2,
        participation_limit=0.01,
        aum_scenarios_usd=(100.0, 1_000.0),
        cost_scenarios_bps=(0.0, 5.0, 25.0),
    )


def _features(*, future_volume: int = 100) -> pl.DataFrame:
    start = date(2026, 1, 1)
    return pl.DataFrame(
        {
            "date": [start + timedelta(days=index) for index in range(5)],
            "symbol": ["AAA"] * 5,
            "raw_close": [10.0] * 5,
            "volume": [100, 100, 100, 100, future_volume],
            "asset_return": [None, 0.01, 0.01, 0.01, 0.01],
        }
    )


def _trades() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "date": [date(2026, 1, 4)],
            "decision_date": [date(2026, 1, 3)],
            "symbol": ["AAA"],
            "weight_delta": [0.5],
        }
    )


def test_capacity_uses_only_liquidity_available_by_decision_date() -> None:
    first = analyze_capacity(
        _features(future_volume=100), trades_by_strategy={"factor": _trades()}, config=_config()
    )
    second = analyze_capacity(
        _features(future_volume=10_000_000),
        trades_by_strategy={"factor": _trades()},
        config=_config(),
    )

    assert first.trades["trailing_adv_usd"].to_list() == second.trades[
        "trailing_adv_usd"
    ].to_list()
    assert (first.trades["adv_as_of_date"] <= first.trades["decision_date"]).all()
    assert first.payload["automatic_aum"] is None
    assert first.payload["recommendation"] is None


def test_participation_scales_linearly_with_aum() -> None:
    result = analyze_capacity(
        _features(), trades_by_strategy={"factor": _trades()}, config=_config()
    )
    rates = result.summary.sort("aum_usd")["max_participation_rate"].to_list()

    assert rates[1] == pytest.approx(rates[0] * 10.0)
    assert result.summary["recommendation"].null_count() == result.summary.height


def test_zero_volume_is_insufficient_liquidity_not_infinite_capacity() -> None:
    features = _features().with_columns(pl.lit(0).alias("volume"))

    result = analyze_capacity(
        features, trades_by_strategy={"factor": _trades()}, config=_config()
    )

    assert set(result.trades["status"].to_list()) == {"insufficient_adv"}
    assert result.trades["participation_rate"].null_count() == result.trades.height
    assert set(result.summary["status"].to_list()) == {"insufficient_data"}
    assert result.summary["max_participation_rate"].null_count() == result.summary.height


def test_cost_robustness_has_no_automatic_selection() -> None:
    decisions = pl.DataFrame(
        {
            "decision_date": [date(2026, 1, 1)],
            "effective_date": [date(2026, 1, 2)],
            "return_start_date": [date(2026, 1, 3)],
            "symbol": ["AAA"],
            "selected": [True],
            "target_weight": [1.0],
        }
    )

    result = run_cost_robustness(
        _features(),
        decisions_by_strategy={"factor": decisions},
        cost_scenarios_bps=(0.0, 5.0, 25.0),
        base_cost_bps=5.0,
    ).sort("transaction_cost_bps")

    assert result.height == 3
    assert result["automatic_selection"].null_count() == result.height
    assert result["recommendation"].null_count() == result.height
    assert result["cagr"].to_list() == sorted(result["cagr"].to_list(), reverse=True)


def test_capacity_config_rejects_aggressive_participation(tmp_path: Path) -> None:
    path = tmp_path / "capacity.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "policy": "research_only_no_automatic_aum",
                "trailing_adv_sessions": 20,
                "minimum_adv_observations": 10,
                "participation_limit": 0.5,
                "aum_scenarios_usd": [100000],
                "cost_scenarios_bps": [0, 5],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(CapacityConfigError, match="participation_limit"):
        load_capacity_config(path)
