"""Price panel for the lab: one read of the warehouse, then numpy only."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import numpy as np

CONNECT_RETRY_SECONDS = 30.0


class LabDataError(RuntimeError):
    """The lab cannot build its panel."""


@dataclass(frozen=True)
class Panel:
    dates: tuple[str, ...]  # ISO, ascending
    symbols: tuple[str, ...]
    prices: np.ndarray  # dates x symbols, adjusted close, NaN where no bar
    volumes: np.ndarray
    fingerprint: str

    @property
    def data_end(self) -> str:
        return self.dates[-1]

    def returns(self) -> np.ndarray:
        """Close-to-close return ending on each date; the first row is NaN."""
        result = np.full_like(self.prices, np.nan)
        with np.errstate(divide="ignore", invalid="ignore"):
            result[1:] = self.prices[1:] / self.prices[:-1] - 1.0
        return result

    def columns(self, symbols: list[str]) -> np.ndarray:
        index = {symbol: position for position, symbol in enumerate(self.symbols)}
        return np.array([index[symbol] for symbol in symbols if symbol in index], dtype=int)


def _connect(path: Path) -> duckdb.DuckDBPyConnection:
    deadline = time.monotonic() + CONNECT_RETRY_SECONDS
    while True:
        try:
            return duckdb.connect(str(path), read_only=True)
        except duckdb.IOException:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.5)


def load_panel(runtime_root: Path, *, as_of: date | None = None) -> Panel:
    """Every stored symbol up to `as_of`. Nothing dated after the cut is read."""
    warehouse = runtime_root / "data" / "atlas.duckdb"
    if not warehouse.is_file():
        raise LabDataError("the analytical warehouse is unavailable")
    cutoff = as_of or date.max
    try:
        with _connect(warehouse) as connection:
            rows = connection.execute(
                """
                SELECT symbol, date, coalesce(adjusted_close, close), volume
                FROM market_prices_eod_latest
                WHERE date <= ? AND close IS NOT NULL
                ORDER BY date, symbol
                """,
                [cutoff],
            ).fetchall()
    except duckdb.Error as exc:
        raise LabDataError(f"cannot read market prices: {exc}") from exc
    if not rows:
        raise LabDataError("no market prices are stored")
    dates = sorted({row[1] for row in rows})
    symbols = sorted({row[0] for row in rows})
    date_index = {day: position for position, day in enumerate(dates)}
    symbol_index = {symbol: position for position, symbol in enumerate(symbols)}
    prices = np.full((len(dates), len(symbols)), np.nan)
    volumes = np.full((len(dates), len(symbols)), np.nan)
    digest = hashlib.sha256()
    for symbol, day, price, volume in rows:
        prices[date_index[day], symbol_index[symbol]] = price
        if volume is not None:
            volumes[date_index[day], symbol_index[symbol]] = volume
        digest.update(f"{symbol}|{day}|{price!r}\n".encode())
    return Panel(
        tuple(day.isoformat() for day in dates),
        tuple(symbols),
        prices,
        volumes,
        digest.hexdigest(),
    )


def rolling_sum(values: np.ndarray, window: int) -> np.ndarray:
    """Trailing sum per column; NaN until the window is full of valid observations."""
    valid = np.isfinite(values)
    filled = np.where(valid, values, 0.0)
    totals = np.cumsum(filled, axis=0)
    counts = np.cumsum(valid, axis=0)
    result = np.full(values.shape, np.nan)
    if values.shape[0] < window:
        return result
    window_total = totals[window - 1 :].copy()
    window_count = counts[window - 1 :].copy()
    window_total[1:] -= totals[:-window]
    window_count[1:] -= counts[:-window]
    result[window - 1 :] = np.where(window_count == window, window_total, np.nan)
    return result


def rolling_std(values: np.ndarray, window: int) -> np.ndarray:
    mean = rolling_sum(values, window) / window
    mean_square = rolling_sum(values**2, window) / window
    variance = np.clip(mean_square - mean**2, 0.0, None) * window / (window - 1)
    return np.sqrt(variance)


def rolling_max(values: np.ndarray, window: int) -> np.ndarray:
    result = np.full(values.shape, np.nan)
    if values.shape[0] < window:
        return result
    view = np.lib.stride_tricks.sliding_window_view(values, window, axis=0)
    result[window - 1 :] = view.max(axis=-1)  # NaN anywhere in the window gives NaN
    return result
