from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl

from atlas_finance.quant.config import load_quant_config
from atlas_finance.quant.dataset import build_features
from atlas_finance.quant.portfolio import build_factor_decisions

PROJECT_ROOT = Path(__file__).parents[1]


def _feature_fixture(periods: int = 430) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for symbol_index, symbol in enumerate(("AAA", "BBB", "CCC", "DDD")):
        for index in range(periods):
            value = 80.0 * (1.0 + 0.0002 * (symbol_index + 1)) ** index
            value *= 1.0 + 0.012 * math.sin((index + symbol_index * 3) / 9.0)
            rows.append(
                {
                    "symbol": symbol,
                    "date": date(2020, 1, 1) + timedelta(days=index),
                    "price": value,
                    "raw_close": value,
                    "volume": 1_000_000 + symbol_index * 10_000,
                    "provider": "fixture",
                    "source_hash": symbol * 16,
                    "observed_at": datetime(2026, 1, 1, tzinfo=UTC),
                    "availability_policy": "next_bar",
                }
            )
    config = load_quant_config(PROJECT_ROOT / "config" / "quant_baseline.json")
    return build_features(pl.DataFrame(rows), config=config)


def test_factor_decisions_obey_point_in_time_and_weight_limits() -> None:
    config = load_quant_config(PROJECT_ROOT / "config" / "quant_baseline.json")
    decisions = build_factor_decisions(_feature_fixture(), config=config)
    selected = decisions.filter(pl.col("selected"))

    assert not selected.is_empty()
    assert (decisions["feature_as_of_date"] == decisions["decision_date"]).all()
    assert (decisions["effective_date"] > decisions["decision_date"]).all()
    assert (decisions["return_start_date"] > decisions["effective_date"]).all()
    assert selected["target_weight"].min() >= 0
    assert selected["target_weight"].max() <= config.portfolio.max_weight + 1e-12
    sums = selected.group_by("decision_date").agg(pl.col("target_weight").sum())
    assert (sums["target_weight"] - 1.0).abs().max() < 1e-9
