from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from atlas_finance.quant.config import load_quant_config
from atlas_finance.quant.robust_optimization import (
    OPTIMIZATION_POLICY,
    RobustOptimizationConfig,
    RobustOptimizationError,
    run_walk_forward_optimization,
)


def _optimization_config() -> RobustOptimizationConfig:
    return RobustOptimizationConfig(
        schema_version=1,
        policy=OPTIMIZATION_POLICY,
        strategy_id="robust_test",
        training_sessions=180,
        minimum_return_observations=90,
        return_shrinkage=0.20,
        covariance_shrinkage=0.40,
        uncertainty_penalty=0.25,
        risk_aversion=0.25,
        turnover_penalty=0.50,
        max_weight=0.45,
        sector_max_weight=0.60,
        max_volatility_ratio_vs_equal_weight=1.05,
        design_aum_usd=100_000.0,
        participation_limit=0.01,
        iterations=250,
        learning_rate=0.01,
        sectors=(
            ("AAA", "Technology"),
            ("BBB", "Technology"),
            ("CCC", "Health"),
            ("DDD", "Industrial"),
        ),
    )


def _features(*, shock_after: int | None = None) -> pl.DataFrame:
    symbols = ("AAA", "BBB", "CCC", "DDD")
    rows: list[dict[str, object]] = []
    start = date(2022, 1, 1)
    prices = {symbol: 100.0 for symbol in symbols}
    for index in range(520):
        current = start + timedelta(days=index)
        for symbol_index, symbol in enumerate(symbols):
            value = 0.0002 * (symbol_index + 1) + 0.002 * (((index + symbol_index) % 7) - 3)
            if shock_after is not None and index >= shock_after:
                value = 0.25 if symbol == "AAA" else -0.10
            prices[symbol] *= 1.0 + value
            rows.append(
                {
                    "date": current,
                    "symbol": symbol,
                    "price": prices[symbol],
                    "raw_close": prices[symbol],
                    "volume": 5_000_000 + symbol_index * 1_000_000,
                    "asset_return": None if index == 0 else value,
                    "momentum_short": 0.05 + symbol_index * 0.01,
                    "momentum_long": 0.10 + symbol_index * 0.01,
                    "volatility": 0.018 + symbol_index * 0.002,
                    "history_sessions": index + 1,
                    "feature_as_of_date": current,
                    "provider": "fixture",
                    "source_hash": "a" * 64,
                    "observed_at": None,
                    "availability_policy": "next_bar",
                    "universe_eligible": True,
                }
            )
    return pl.DataFrame(rows, strict=False, infer_schema_length=None)


def test_walk_forward_optimizer_enforces_constraints_and_temporal_training() -> None:
    result = run_walk_forward_optimization(
        _features(),
        quant_config=load_quant_config(Path("config/quant_baseline.json")),
        optimization_config=_optimization_config(),
    )

    assert result.payload["status"] == "complete"
    assert result.payload["automatic_selection"] is None
    assert (result.diagnostics["training_end"] < result.diagnostics["decision_date"]).all()
    assert (result.diagnostics["maximum_weight"] <= 0.45 + 1e-8).all()
    assert (result.diagnostics["maximum_sector_weight"] <= 0.60 + 1e-8).all()
    assert result.diagnostics["constraints_passed"].all()
    sums = (
        result.decisions.filter(pl.col("selected"))
        .group_by("decision_date")
        .agg(pl.col("target_weight").sum().alias("weight"))
    )
    assert all(value == pytest.approx(1.0) for value in sums["weight"].to_list())


def test_future_return_changes_do_not_alter_prior_optimization() -> None:
    baseline = run_walk_forward_optimization(
        _features(),
        quant_config=load_quant_config(Path("config/quant_baseline.json")),
        optimization_config=_optimization_config(),
    )
    shocked = run_walk_forward_optimization(
        _features(shock_after=490),
        quant_config=load_quant_config(Path("config/quant_baseline.json")),
        optimization_config=_optimization_config(),
    )
    cutoff = date(2022, 1, 1) + timedelta(days=489)
    columns = ["decision_date", "symbol", "selected", "target_weight"]

    assert (
        baseline.decisions.filter(pl.col("decision_date") <= cutoff)
        .select(columns)
        .equals(shocked.decisions.filter(pl.col("decision_date") <= cutoff).select(columns))
    )


def test_optimizer_rejects_missing_sector_mapping() -> None:
    config = _optimization_config()
    invalid = RobustOptimizationConfig(**{**config.__dict__, "sectors": (("AAA", "Technology"),)})

    with pytest.raises(RobustOptimizationError, match="sector mapping"):
        run_walk_forward_optimization(
            _features(),
            quant_config=load_quant_config(Path("config/quant_baseline.json")),
            optimization_config=invalid,
        )
