from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta

import polars as pl

from atlas_finance.connectors.market_data import ADJUSTED_PRICE_BASIS, MarketPriceBundle
from atlas_finance.quality import validate_prices


@dataclass(frozen=True)
class MarketPriceQualityReport:
    symbol: str
    rows: int
    start_date: str | None
    end_date: str | None
    future_rows: int
    weekend_rows: int
    extreme_return_rows: int
    stale_latest_bar: bool
    snapshot_future_dated: bool
    snapshot_stale: bool
    source_hash_valid: bool
    corporate_actions_identified: bool
    dividend_events: int
    split_events: int
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def is_valid(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, object]:
        return asdict(self) | {"is_valid": self.is_valid}


def validate_market_price_bundle(
    bundle: MarketPriceBundle, *, now: datetime | None = None
) -> MarketPriceQualityReport:
    evaluated_at = now or datetime.now(UTC)
    prices = bundle.prices
    base = validate_prices(prices)
    errors = list(base.errors)
    warnings: list[str] = []

    symbols = set(prices.get_column("symbol").to_list()) if "symbol" in prices.columns else set()
    if symbols != {bundle.symbol}:
        errors.append(f"price rows do not belong exclusively to {bundle.symbol}")
    source_hash_valid = _is_sha256(bundle.snapshot.sha256)
    if not source_hash_valid:
        errors.append("market snapshot has an invalid SHA-256")
    if "source_hash" in prices.columns:
        linked_hashes = set(prices.get_column("source_hash").to_list())
        if linked_hashes != {bundle.snapshot.sha256}:
            errors.append("one or more price rows are not linked to the market snapshot")
    else:
        errors.append("price rows are missing source_hash lineage")
    lineage_expectations = {
        "source_url": bundle.snapshot.url,
        "observed_at": bundle.snapshot.observed_at,
        "provider": bundle.provider,
        "price_basis": bundle.price_basis,
        "availability_policy": bundle.availability_policy,
    }
    for column, expected in lineage_expectations.items():
        if column not in prices.columns:
            errors.append(f"price rows are missing {column} lineage")
        elif set(prices.get_column(column).to_list()) != {expected}:
            errors.append(f"one or more price rows have inconsistent {column} lineage")

    corporate_actions_identified = False
    dividend_events = 0
    split_events = 0
    if bundle.price_basis == ADJUSTED_PRICE_BASIS:
        required_action_columns = ("adjusted_close", "dividend_amount", "split_coefficient")
        missing_action_columns = [
            column for column in required_action_columns if column not in prices.columns
        ]
        if missing_action_columns:
            errors.append(
                "adjusted market rows are missing: " + ", ".join(missing_action_columns)
            )
        else:
            nulls = sum(
                prices.get_column(column).null_count() for column in required_action_columns
            )
            invalid_adjusted = int(
                prices.select((pl.col("adjusted_close") <= 0).sum()).item()
            )
            invalid_dividends = int(
                prices.select((pl.col("dividend_amount") < 0).sum()).item()
            )
            invalid_splits = int(
                prices.select((pl.col("split_coefficient") <= 0).sum()).item()
            )
            if nulls:
                errors.append(f"adjusted market rows contain {nulls} null action values")
            if invalid_adjusted or invalid_dividends or invalid_splits:
                errors.append("adjusted market rows contain invalid action or adjusted values")
            dividend_events = int(
                prices.select((pl.col("dividend_amount") > 0).sum()).item()
            )
            split_events = int(
                prices.select((pl.col("split_coefficient") != 1.0).sum()).item()
            )
            corporate_actions_identified = not (
                nulls or invalid_adjusted or invalid_dividends or invalid_splits
            )

    try:
        observed_at = datetime.fromisoformat(bundle.snapshot.observed_at)
    except ValueError:
        observed_at = None
        errors.append("market snapshot has an invalid observed_at timestamp")
    snapshot_future_dated = bool(
        observed_at and observed_at.tzinfo and observed_at > evaluated_at + timedelta(minutes=5)
    )
    snapshot_stale = bool(
        observed_at and observed_at.tzinfo and evaluated_at - observed_at > timedelta(hours=24)
    )
    if observed_at and observed_at.tzinfo is None:
        errors.append("market snapshot has a timezone-naive observed_at timestamp")
    if snapshot_future_dated:
        errors.append("market snapshot is future-dated")
    if snapshot_stale:
        warnings.append("market snapshot is older than twenty-four hours")

    dates = prices.get_column("date").to_list() if "date" in prices.columns else []
    future_rows = sum(value > evaluated_at.date() for value in dates if isinstance(value, date))
    weekend_rows = sum(value.weekday() >= 5 for value in dates if isinstance(value, date))
    if future_rows:
        errors.append(f"found {future_rows} future-dated market rows")
    if weekend_rows:
        warnings.append(f"found {weekend_rows} weekend market rows")

    extreme_return_rows = 0
    if prices.height > 1 and "close" in prices.columns:
        extreme_return_rows = int(
            prices.sort("date")
            .select((pl.col("close").pct_change().abs() > 0.8).fill_null(False).sum())
            .item()
        )
        if extreme_return_rows:
            warnings.append(
                f"found {extreme_return_rows} absolute daily returns above 80%; "
                "check corporate actions"
            )

    start = min(dates) if dates else None
    end = max(dates) if dates else None
    stale_latest_bar = bool(end and evaluated_at.date() - end > timedelta(days=7))
    if stale_latest_bar:
        warnings.append("latest market bar is older than seven calendar days")

    return MarketPriceQualityReport(
        symbol=bundle.symbol,
        rows=prices.height,
        start_date=start.isoformat() if start else None,
        end_date=end.isoformat() if end else None,
        future_rows=future_rows,
        weekend_rows=weekend_rows,
        extreme_return_rows=extreme_return_rows,
        stale_latest_bar=stale_latest_bar,
        snapshot_future_dated=snapshot_future_dated,
        snapshot_stale=snapshot_stale,
        source_hash_valid=source_hash_valid,
        corporate_actions_identified=corporate_actions_identified,
        dividend_events=dividend_events,
        split_events=split_events,
        errors=tuple(dict.fromkeys(errors)),
        warnings=tuple(warnings),
    )


def _is_sha256(value: str) -> bool:
    return len(value) == 64 and all(character in "0123456789abcdef" for character in value.lower())
