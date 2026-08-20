from __future__ import annotations

import math
import random
from datetime import date, timedelta

import polars as pl


def generate_demo_prices(
    *,
    start: date = date(2024, 1, 2),
    periods: int = 320,
    symbols: tuple[str, ...] = ("AAPL_DEMO", "MSFT_DEMO", "NVDA_DEMO", "SPY_DEMO"),
    seed: int = 20260819,
) -> pl.DataFrame:
    """Create deterministic OHLCV data for an offline end-to-end demonstration."""
    if periods < 30:
        raise ValueError("periods must be at least 30")
    if not symbols:
        raise ValueError("at least one symbol is required")

    rng = random.Random(seed)
    trading_days: list[date] = []
    cursor = start
    while len(trading_days) < periods:
        if cursor.weekday() < 5:
            trading_days.append(cursor)
        cursor += timedelta(days=1)

    rows: list[dict[str, object]] = []
    for symbol_index, symbol in enumerate(symbols):
        previous_close = 80.0 + symbol_index * 35.0
        drift = 0.00015 + symbol_index * 0.00008
        volatility = 0.009 + symbol_index * 0.0015

        for day_index, trading_day in enumerate(trading_days):
            cycle = math.sin((day_index + symbol_index * 7) / 17.0) * 0.0018
            shock = rng.gauss(0.0, volatility)
            close = max(1.0, previous_close * (1.0 + drift + cycle + shock))
            open_price = previous_close * (1.0 + rng.gauss(0.0, volatility / 5.0))
            high = max(open_price, close) * (1.0 + abs(rng.gauss(0.0, 0.0025)))
            low = min(open_price, close) * (1.0 - abs(rng.gauss(0.0, 0.0025)))
            volume = int((900_000 + symbol_index * 300_000) * (0.75 + rng.random() * 0.5))
            rows.append(
                {
                    "symbol": symbol,
                    "date": trading_day,
                    "open": round(open_price, 6),
                    "high": round(high, 6),
                    "low": round(low, 6),
                    "close": round(close, 6),
                    "volume": volume,
                    "source": "synthetic_demo",
                }
            )
            previous_close = close

    return pl.DataFrame(rows).with_columns(
        pl.col("date").cast(pl.Date),
        pl.col("volume").cast(pl.Int64),
    )
