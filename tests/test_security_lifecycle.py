from __future__ import annotations

from datetime import date, datetime, timedelta

import polars as pl
import pytest

from atlas_finance.quant.security_lifecycle import (
    SecurityLifecycleError,
    build_security_lifecycle_package,
    select_price_vintage,
)


def _listings(status: str) -> pl.DataFrame:
    delisted = status == "delisted"
    symbol = "OLD" if delisted else "LIVE"
    return pl.DataFrame(
        {
            "symbol": [symbol],
            "name": ["Old Corp" if delisted else "Live Corp"],
            "exchange": ["NYSE"],
            "asset_type": ["Stock"],
            "listing_date": [date(2012, 1, 3)],
            "delisting_date": [date(2020, 1, 6) if delisted else None],
            "status": [status],
            "listing_as_of_date": [date(2026, 8, 22)],
            "observed_at": [datetime(2026, 8, 22)],
            "source_hash": [("d" if delisted else "a") * 64],
            "source_url": [f"https://example.invalid/{status}"],
            "source_reference": [f"fixture/{status}.csv#{symbol}:2"],
        }
    )


def _prices(*, last_old_date: date = date(2020, 1, 6)) -> pl.DataFrame:
    observed = datetime(2026, 8, 22)
    previous_old_date = min(date(2020, 1, 3), last_old_date - timedelta(days=2))
    return pl.DataFrame(
        {
            "symbol": ["OLD", "OLD", "LIVE", "LIVE"],
            "date": [previous_old_date, last_old_date, date(2020, 1, 3), date(2020, 1, 6)],
            "price": [10.0, 8.0, 20.0, 21.0],
            "raw_close": [10.0, 8.0, 20.0, 21.0],
            "provider": ["tiingo"] * 4,
            "source_hash": ["p" * 64] * 4,
            "observed_at": [observed] * 4,
        }
    )


def test_lifecycle_package_controls_survivorship_only_with_verified_exit() -> None:
    package = build_security_lifecycle_package(
        _listings("active"),
        _listings("delisted"),
        _prices(),
        universe_id="verified_pilot",
        label="Verified lifecycle pilot",
        analysis_start=date(2019, 1, 1),
        analysis_end=date(2021, 1, 1),
    )

    assert package.audit.passed is True
    assert package.universe.survivorship_controlled is True
    assert package.universe.delistings_included is True
    exit_row = package.exit_returns.row(0, named=True)
    assert exit_row["exit_return"] == pytest.approx(-0.2)
    assert exit_row["price_source_hash"] == "p" * 64
    assert package.summary()["recommendation"] is None
    assert len(package.package_sha256) == 64


def test_stale_exit_price_prevents_survivorship_control_claim() -> None:
    package = build_security_lifecycle_package(
        _listings("active"),
        _listings("delisted"),
        _prices(last_old_date=date(2019, 12, 1)),
        universe_id="incomplete_pilot",
        label="Incomplete lifecycle pilot",
        analysis_start=date(2019, 1, 1),
        analysis_end=date(2021, 1, 1),
        maximum_exit_gap_days=10,
    )

    assert package.audit.passed is False
    assert package.universe.survivorship_controlled is False
    assert package.exit_returns.row(0, named=True)["status"] == "stale_exit_price"
    assert package.audit.missing_exit_symbols == ("OLD",)


def test_price_vintage_selection_cannot_use_future_snapshot() -> None:
    base = _prices()
    older = base.with_columns(
        pl.lit(datetime(2026, 1, 1)).alias("observed_at"),
        pl.lit("o" * 64).alias("source_hash"),
        (pl.col("price") - 1.0).alias("price"),
    )
    combined = pl.concat([older, base], how="vertical_relaxed")

    selected = select_price_vintage(
        combined,
        knowledge_cutoff=datetime(2026, 6, 1),
    )

    assert set(selected["source_hash"].unique().to_list()) == {"o" * 64}
    assert selected["price"].to_list() == older.sort(["symbol", "date"])["price"].to_list()


def test_point_in_time_lifecycle_requires_listing_dates() -> None:
    active = _listings("active").with_columns(pl.lit(None).cast(pl.Date).alias("listing_date"))

    with pytest.raises(SecurityLifecycleError, match="require listing_date"):
        build_security_lifecycle_package(
            active,
            _listings("delisted"),
            _prices(),
            universe_id="invalid_pilot",
            label="Invalid",
            analysis_start=date(2019, 1, 1),
            analysis_end=date(2021, 1, 1),
        )
