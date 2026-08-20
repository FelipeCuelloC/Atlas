from __future__ import annotations

from dataclasses import dataclass

import polars as pl


@dataclass(frozen=True)
class BacktestResult:
    signals: pl.DataFrame
    equity: pl.DataFrame


def run_momentum_backtest(
    prices: pl.DataFrame,
    *,
    lookback: int = 20,
    top_n: int = 2,
    transaction_cost_bps: float = 5.0,
) -> BacktestResult:
    """Run a simple long-only cross-sectional momentum simulation.

    The signal is shifted by one trading observation before it becomes a target weight. This is the
    central anti-lookahead invariant of the day-one prototype.
    """
    if lookback < 1:
        raise ValueError("lookback must be positive")
    if top_n < 1:
        raise ValueError("top_n must be positive")
    if transaction_cost_bps < 0:
        raise ValueError("transaction_cost_bps cannot be negative")

    featured = (
        prices.sort(["symbol", "date"])
        .with_columns(
            (pl.col("close") / pl.col("close").shift(1).over("symbol") - 1.0).alias("asset_return"),
            (pl.col("close") / pl.col("close").shift(lookback).over("symbol") - 1.0).alias(
                "momentum"
            ),
        )
        .with_columns(pl.col("momentum").shift(1).over("symbol").alias("signal"))
        .with_columns(
            pl.when(pl.col("signal").is_not_null())
            .then(pl.col("signal").rank(method="ordinal", descending=True).over("date"))
            .otherwise(None)
            .alias("rank")
        )
        .with_columns(
            pl.when(pl.col("signal").is_not_null() & (pl.col("rank") <= top_n))
            .then(1.0 / top_n)
            .otherwise(0.0)
            .alias("weight")
        )
        .with_columns(
            pl.col("weight").shift(1).over("symbol").fill_null(0.0).alias("previous_weight")
        )
        .with_columns((pl.col("weight") - pl.col("previous_weight")).alias("weight_delta"))
    )

    daily = (
        featured.group_by("date")
        .agg(
            (pl.col("weight") * pl.col("asset_return").fill_null(0.0)).sum().alias("gross_return"),
            pl.col("weight_delta").abs().sum().alias("absolute_asset_turnover"),
            pl.col("weight").sum().alias("invested_weight"),
            pl.col("previous_weight").sum().alias("previous_invested_weight"),
        )
        .sort("date")
        .with_columns(
            (
                0.5
                * (
                    pl.col("absolute_asset_turnover")
                    + (
                        (1.0 - pl.col("invested_weight"))
                        - (1.0 - pl.col("previous_invested_weight"))
                    ).abs()
                )
            ).alias("turnover")
        )
        .with_columns((pl.col("turnover") * transaction_cost_bps / 10_000.0).alias("cost"))
        .with_columns((pl.col("gross_return") - pl.col("cost")).alias("net_return"))
        .with_columns((1.0 + pl.col("net_return")).cum_prod().alias("equity"))
        .select("date", "gross_return", "turnover", "cost", "net_return", "equity")
    )

    return BacktestResult(
        signals=featured.select(
            "date",
            "symbol",
            "close",
            "asset_return",
            "momentum",
            "signal",
            "rank",
            "weight",
            "previous_weight",
            "weight_delta",
        ),
        equity=daily,
    )
