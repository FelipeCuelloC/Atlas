from __future__ import annotations

from dataclasses import asdict, dataclass

import polars as pl

REQUIRED_PRICE_COLUMNS = {
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "source",
}


@dataclass(frozen=True)
class QualityReport:
    rows: int
    symbols: int
    null_cells: int
    duplicate_keys: int
    nonpositive_prices: int
    negative_volumes: int
    invalid_ohlc_rows: int
    errors: tuple[str, ...]

    @property
    def is_valid(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, object]:
        return asdict(self) | {"is_valid": self.is_valid}


def validate_prices(prices: pl.DataFrame) -> QualityReport:
    missing = sorted(REQUIRED_PRICE_COLUMNS.difference(prices.columns))
    if missing:
        return QualityReport(
            rows=prices.height,
            symbols=0,
            null_cells=0,
            duplicate_keys=0,
            nonpositive_prices=0,
            negative_volumes=0,
            invalid_ohlc_rows=0,
            errors=(f"missing required columns: {', '.join(missing)}",),
        )

    null_cells = sum(prices.get_column(column).null_count() for column in REQUIRED_PRICE_COLUMNS)
    duplicate_keys = int(prices.select(["symbol", "date", "source"]).is_duplicated().sum())
    nonpositive_prices = int(
        prices.select(
            pl.any_horizontal(
                pl.col("open") <= 0,
                pl.col("high") <= 0,
                pl.col("low") <= 0,
                pl.col("close") <= 0,
            ).sum()
        ).item()
    )
    negative_volumes = int(prices.select((pl.col("volume") < 0).sum()).item())
    invalid_ohlc_rows = int(
        prices.select(
            pl.any_horizontal(
                pl.col("high") < pl.col("low"),
                pl.col("high") < pl.col("open"),
                pl.col("high") < pl.col("close"),
                pl.col("low") > pl.col("open"),
                pl.col("low") > pl.col("close"),
            ).sum()
        ).item()
    )

    errors: list[str] = []
    if prices.is_empty():
        errors.append("dataset is empty")
    if null_cells:
        errors.append(f"found {null_cells} null cells")
    if duplicate_keys:
        errors.append(f"found {duplicate_keys} duplicate symbol/date/source keys")
    if nonpositive_prices:
        errors.append(f"found {nonpositive_prices} rows with nonpositive prices")
    if negative_volumes:
        errors.append(f"found {negative_volumes} rows with negative volume")
    if invalid_ohlc_rows:
        errors.append(f"found {invalid_ohlc_rows} rows with inconsistent OHLC values")

    return QualityReport(
        rows=prices.height,
        symbols=prices.get_column("symbol").n_unique(),
        null_cells=null_cells,
        duplicate_keys=duplicate_keys,
        nonpositive_prices=nonpositive_prices,
        negative_volumes=negative_volumes,
        invalid_ohlc_rows=invalid_ohlc_rows,
        errors=tuple(errors),
    )
