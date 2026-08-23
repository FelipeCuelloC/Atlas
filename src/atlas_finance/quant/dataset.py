from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date

import polars as pl

from atlas_finance.quant.config import QuantConfig
from atlas_finance.quant.universe import UniverseContract, apply_universe_membership
from atlas_finance.storage import Warehouse


class QuantDatasetError(ValueError):
    """Raised when stored market data cannot support a point-in-time experiment."""


@dataclass(frozen=True)
class QuantDataset:
    prices: pl.DataFrame
    features: pl.DataFrame
    data_sha256: str
    symbols: tuple[str, ...]
    providers: tuple[str, ...]
    source_hashes: tuple[str, ...]
    start_date: date
    end_date: date


def load_quant_dataset(
    warehouse: Warehouse,
    *,
    symbols: list[str],
    as_of: date,
    config: QuantConfig,
    universe: UniverseContract | None = None,
) -> QuantDataset:
    normalized_symbols = tuple(dict.fromkeys(symbol.strip().upper() for symbol in symbols))
    if len(normalized_symbols) < config.portfolio.min_positions:
        raise QuantDatasetError("watchlist has fewer symbols than min_positions")

    frames: list[pl.DataFrame] = []
    for symbol in normalized_symbols:
        frame = warehouse.load_market_prices(symbol, as_of=as_of.isoformat())
        if frame.is_empty():
            raise QuantDatasetError(f"no stored market history for {symbol}")
        frames.append(frame)
    prices = pl.concat(frames, how="vertical_relaxed").sort(["symbol", "date"])
    _validate_prices(prices, expected_symbols=normalized_symbols, config=config)

    canonical = prices.select(
        pl.col("symbol").cast(pl.String),
        pl.col("date").cast(pl.Date),
        pl.col("adjusted_close").cast(pl.Float64).alias("price"),
        pl.col("close").cast(pl.Float64).alias("raw_close"),
        pl.col("volume").cast(pl.Int64),
        pl.col("provider").cast(pl.String),
        pl.col("source_hash").cast(pl.String),
        pl.col("observed_at").cast(pl.Datetime),
        pl.col("availability_policy").cast(pl.String),
    ).sort(["symbol", "date"])
    features = build_features(canonical, config=config)
    if universe is not None:
        features = apply_universe_membership(features, contract=universe)
    digest_frame = canonical.select(
        "symbol", "date", "price", "raw_close", "volume", "provider", "source_hash"
    )
    data_sha256 = hashlib.sha256(digest_frame.write_csv().encode("utf-8")).hexdigest()
    providers = tuple(sorted(str(value) for value in canonical["provider"].unique().to_list()))
    source_hashes = tuple(
        sorted(str(value) for value in canonical["source_hash"].unique().to_list())
    )
    start = canonical["date"].min()
    end = canonical["date"].max()
    if not isinstance(start, date) or not isinstance(end, date):
        raise QuantDatasetError("market date range is unavailable")
    return QuantDataset(
        prices=canonical,
        features=features,
        data_sha256=data_sha256,
        symbols=normalized_symbols,
        providers=providers,
        source_hashes=source_hashes,
        start_date=start,
        end_date=end,
    )


def build_features(prices: pl.DataFrame, *, config: QuantConfig) -> pl.DataFrame:
    feature = config.features
    ordered = prices.sort(["symbol", "date"])
    return (
        ordered.with_columns(
            (pl.col("price") / pl.col("price").shift(1).over("symbol") - 1.0).alias("asset_return"),
            (
                pl.col("price")
                / pl.col("price").shift(feature.momentum_short_sessions).over("symbol")
                - 1.0
            ).alias("momentum_short"),
            (
                pl.col("price")
                / pl.col("price").shift(feature.momentum_long_sessions).over("symbol")
                - 1.0
            ).alias("momentum_long"),
            pl.col("date").cum_count().over("symbol").alias("history_sessions"),
        )
        .with_columns(
            pl.col("asset_return")
            .rolling_std(
                window_size=feature.volatility_sessions,
                min_samples=feature.volatility_sessions,
            )
            .over("symbol")
            .alias("volatility"),
            pl.col("date").alias("feature_as_of_date"),
        )
        .select(
            "date",
            "symbol",
            "price",
            "raw_close",
            "volume",
            "asset_return",
            "momentum_short",
            "momentum_long",
            "volatility",
            "history_sessions",
            "feature_as_of_date",
            "provider",
            "source_hash",
            "observed_at",
            "availability_policy",
        )
    )


def _validate_prices(
    prices: pl.DataFrame,
    *,
    expected_symbols: tuple[str, ...],
    config: QuantConfig,
) -> None:
    required = {
        "symbol",
        "date",
        "close",
        config.price_field,
        "volume",
        "provider",
        "source_hash",
        "observed_at",
        "availability_policy",
    }
    missing = sorted(required.difference(prices.columns))
    if missing:
        raise QuantDatasetError(f"stored market history is missing columns: {missing}")
    duplicates = prices.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if not duplicates.is_empty():
        raise QuantDatasetError("latest market view contains duplicate symbol-date rows")
    if prices[config.price_field].null_count() > 0:
        raise QuantDatasetError(f"{config.price_field} contains null values")
    invalid_prices = prices.filter(pl.col(config.price_field) <= 0)
    if not invalid_prices.is_empty():
        raise QuantDatasetError(f"{config.price_field} contains non-positive values")
    policies = set(str(value) for value in prices["availability_policy"].unique().to_list())
    if policies != {"next_bar"}:
        raise QuantDatasetError(f"unsupported availability policies: {sorted(policies)}")
    available = set(str(value).upper() for value in prices["symbol"].unique().to_list())
    missing_symbols = sorted(set(expected_symbols).difference(available))
    if missing_symbols:
        raise QuantDatasetError(f"missing symbols after market load: {missing_symbols}")
