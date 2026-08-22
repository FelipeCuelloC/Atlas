from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import polars as pl

RAW_PRICE_BASIS = "raw"
ADJUSTED_PRICE_BASIS = "raw_ohlcv_with_adjusted_close_and_actions"
AVAILABILITY_POLICY = "next_bar"


class MarketDataError(RuntimeError):
    """Base class for actionable market-data errors."""


class MarketDataConfigurationError(MarketDataError):
    pass


class MarketDataTransportError(MarketDataError):
    pass


class MarketDataResponseError(MarketDataError):
    pass


@dataclass(frozen=True)
class MarketSnapshot:
    raw: bytes
    url: str
    observed_at: str
    sha256: str
    path: Path
    cache_hit: bool


@dataclass(frozen=True)
class MarketPriceBundle:
    symbol: str
    provider: str
    price_basis: str
    currency: str
    availability_policy: str
    prices: pl.DataFrame
    snapshot: MarketSnapshot


class MarketDataClient(Protocol):
    def fetch_daily(
        self,
        symbol: str,
        *,
        refresh: bool = False,
        offline: bool = False,
    ) -> MarketPriceBundle: ...
