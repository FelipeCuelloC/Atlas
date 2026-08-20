from __future__ import annotations

import polars as pl

from atlas_finance.demo_data import generate_demo_prices
from atlas_finance.quality import validate_prices


def test_demo_prices_pass_quality_gate() -> None:
    report = validate_prices(generate_demo_prices(periods=40))

    assert report.is_valid
    assert report.rows == 160
    assert report.symbols == 4


def test_quality_gate_detects_duplicate_and_bad_price() -> None:
    prices = generate_demo_prices(periods=30)
    bad_row = prices.head(1).with_columns(pl.lit(-1.0).alias("close"))
    report = validate_prices(pl.concat([prices, bad_row]))

    assert not report.is_valid
    assert report.duplicate_keys == 2
    assert report.nonpositive_prices == 1
    assert report.invalid_ohlc_rows == 1


def test_quality_gate_detects_null_and_negative_volume() -> None:
    prices = generate_demo_prices(periods=30).with_row_index()
    damaged = prices.with_columns(
        pl.when(pl.col("index") == 0).then(None).otherwise(pl.col("close")).alias("close"),
        pl.when(pl.col("index") == 1).then(-10).otherwise(pl.col("volume")).alias("volume"),
    ).drop("index")

    report = validate_prices(damaged)

    assert not report.is_valid
    assert report.null_cells == 1
    assert report.negative_volumes == 1
