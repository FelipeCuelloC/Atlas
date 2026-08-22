from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl

from atlas_finance.connectors.market_data import (
    ADJUSTED_PRICE_BASIS,
    AVAILABILITY_POLICY,
    RAW_PRICE_BASIS,
    MarketDataConfigurationError,
    MarketDataError,
    MarketDataResponseError,
    MarketDataTransportError,
    MarketPriceBundle,
    MarketSnapshot,
)

API_URL = "https://www.alphavantage.co/query"
PROVIDER = "alpha_vantage"
RAW_FUNCTION = "TIME_SERIES_DAILY"
ADJUSTED_FUNCTION = "TIME_SERIES_DAILY_ADJUSTED"
Transport = Callable[[str, dict[str, str], float], bytes]

__all__ = [
    "ADJUSTED_FUNCTION",
    "ADJUSTED_PRICE_BASIS",
    "API_URL",
    "AlphaVantageClient",
    "MarketDataConfigurationError",
    "MarketDataError",
    "MarketDataResponseError",
    "MarketDataTransportError",
    "MarketPriceBundle",
    "MarketSnapshot",
    "parse_daily_csv",
    "parse_daily_json",
]


class AlphaVantageClient:
    def __init__(
        self,
        runtime_root: Path,
        *,
        api_key: str | None,
        transport: Transport | None = None,
        timeout: float = 30.0,
        outputsize: str = "full",
        adjusted: bool = False,
    ) -> None:
        if outputsize not in {"compact", "full"}:
            raise ValueError("outputsize must be 'compact' or 'full'")
        self.cache_root = runtime_root.resolve() / "raw" / "market" / PROVIDER
        self.api_key = api_key.strip() if api_key else None
        self.transport = transport or self._urlopen_transport
        self.timeout = timeout
        self.outputsize = outputsize
        self.adjusted = adjusted

    def fetch_daily(
        self,
        symbol: str,
        *,
        refresh: bool = False,
        offline: bool = False,
    ) -> MarketPriceBundle:
        normalized = _normalize_symbol(symbol)
        function = ADJUSTED_FUNCTION if self.adjusted else RAW_FUNCTION
        public_url = _build_url(
            normalized,
            api_key=None,
            outputsize=self.outputsize,
            function=function,
        )
        cache_dir = self.cache_root / f"{function.lower()}-{normalized}-{self.outputsize}"
        metadata_path = cache_dir / "latest.meta.json"
        cached = self._read_cached_snapshot(metadata_path)
        if cached and cached.url != public_url:
            raise MarketDataResponseError(
                f"cached market response URL does not match requested symbol {normalized}"
            )
        if cached and (offline or (not refresh and _is_fresh(cached, timedelta(hours=20)))):
            snapshot = MarketSnapshot(**{**cached.__dict__, "cache_hit": True})
            return _bundle_from_snapshot(normalized, snapshot, adjusted=self.adjusted)
        if offline:
            raise MarketDataTransportError(
                f"no cached Alpha Vantage response is available for {normalized}"
            )
        if not self.api_key:
            raise MarketDataConfigurationError(
                "ALPHA_VANTAGE_API_KEY is required for live prices; "
                "use --offline after a cache exists"
            )

        request_url = _build_url(
            normalized,
            api_key=self.api_key,
            outputsize=self.outputsize,
            function=function,
        )
        try:
            raw = self.transport(
                request_url,
                {"Accept": "application/json, text/csv", "User-Agent": "Atlas/0.3 local-research"},
                self.timeout,
            )
        except urllib.error.HTTPError as exc:
            raise MarketDataTransportError(
                f"Alpha Vantage request failed for {normalized} with HTTP {exc.code}"
            ) from exc
        except (OSError, urllib.error.URLError) as exc:
            raise MarketDataTransportError(
                f"Alpha Vantage request failed for {normalized} with {type(exc).__name__}"
            ) from exc
        _raise_for_provider_error(raw)

        observed_at = datetime.now(UTC).isoformat()
        digest = hashlib.sha256(raw).hexdigest()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        cache_dir.mkdir(parents=True, exist_ok=True)
        suffix = ".json" if raw.lstrip().startswith(b"{") else ".csv"
        snapshot_path = cache_dir / f"{stamp}-{digest[:12]}{suffix}"
        _atomic_write(snapshot_path, raw)
        metadata = {
            "url": public_url,
            "observed_at": observed_at,
            "sha256": digest,
            "snapshot_file": snapshot_path.name,
        }
        _atomic_write(metadata_path, json.dumps(metadata, indent=2, sort_keys=True).encode())
        snapshot = MarketSnapshot(raw, public_url, observed_at, digest, snapshot_path, False)
        return _bundle_from_snapshot(normalized, snapshot, adjusted=self.adjusted)

    def _read_cached_snapshot(self, metadata_path: Path) -> MarketSnapshot | None:
        if not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text("utf-8"))
            cache_dir = metadata_path.parent.resolve()
            snapshot_path = (cache_dir / metadata["snapshot_file"]).resolve()
            if snapshot_path.parent != cache_dir or snapshot_path.suffix not in {".csv", ".json"}:
                raise MarketDataResponseError(f"unsafe market cache snapshot path: {snapshot_path}")
            raw = snapshot_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != metadata["sha256"]:
                raise MarketDataResponseError(
                    f"cached market response failed hash verification: {snapshot_path}"
                )
            return MarketSnapshot(
                raw=raw,
                url=str(metadata["url"]),
                observed_at=str(metadata["observed_at"]),
                sha256=digest,
                path=snapshot_path,
                cache_hit=True,
            )
        except (KeyError, OSError, json.JSONDecodeError) as exc:
            raise MarketDataResponseError(
                f"invalid market cache metadata: {metadata_path}"
            ) from exc

    @staticmethod
    def _urlopen_transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()


def parse_daily_csv(
    symbol: str, snapshot: MarketSnapshot, *, adjusted: bool = False
) -> pl.DataFrame:
    _raise_for_provider_error(snapshot.raw)
    try:
        text = snapshot.raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MarketDataResponseError("Alpha Vantage returned non-UTF-8 price data") from exc
    reader = csv.DictReader(io.StringIO(text))
    required = {"timestamp", "open", "high", "low", "close", "volume"}
    if adjusted:
        required |= {"adjusted_close", "dividend_amount", "split_coefficient"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise MarketDataResponseError("Alpha Vantage CSV is missing required daily price columns")

    rows: list[dict[str, object]] = []
    for line_number, row in enumerate(reader, start=2):
        try:
            trade_date = datetime.strptime(row["timestamp"], "%Y-%m-%d").date()
            open_price = float(row["open"])
            high_price = float(row["high"])
            low_price = float(row["low"])
            close_price = float(row["close"])
            volume = int(row["volume"])
            adjusted_close = float(row["adjusted_close"]) if adjusted else None
            dividend_amount = float(row["dividend_amount"]) if adjusted else None
            split_coefficient = float(row["split_coefficient"]) if adjusted else None
        except (KeyError, TypeError, ValueError) as exc:
            raise MarketDataResponseError(
                f"Alpha Vantage CSV has an invalid value on line {line_number}"
            ) from exc
        numeric_values = (open_price, high_price, low_price, close_price)
        if adjusted:
            numeric_values += (adjusted_close, dividend_amount, split_coefficient)
        if not all(math.isfinite(value) for value in numeric_values):
            raise MarketDataResponseError(
                f"Alpha Vantage CSV has a non-finite price on line {line_number}"
            )
        rows.append(
            _price_row(
                symbol=symbol,
                trade_date=trade_date,
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
                snapshot=snapshot,
                adjusted_close=adjusted_close,
                dividend_amount=dividend_amount,
                split_coefficient=split_coefficient,
                adjusted=adjusted,
            )
        )
    if not rows:
        raise MarketDataResponseError("Alpha Vantage CSV contains no daily price rows")
    return pl.DataFrame(rows, strict=False, infer_schema_length=None).sort("date")


def parse_daily_json(
    symbol: str, snapshot: MarketSnapshot, *, adjusted: bool = False
) -> pl.DataFrame:
    try:
        payload = json.loads(snapshot.raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketDataResponseError("Alpha Vantage returned malformed daily JSON") from exc
    if not isinstance(payload, dict):
        raise MarketDataResponseError("Alpha Vantage daily JSON is not an object")
    _raise_for_provider_error(snapshot.raw)
    time_series = payload.get("Time Series (Daily)")
    if not isinstance(time_series, dict) or not time_series:
        raise MarketDataResponseError("Alpha Vantage JSON is missing Time Series (Daily)")

    rows: list[dict[str, object]] = []
    for timestamp, values in time_series.items():
        if not isinstance(values, dict):
            raise MarketDataResponseError(f"Alpha Vantage JSON has invalid values for {timestamp}")
        try:
            trade_date = datetime.strptime(str(timestamp), "%Y-%m-%d").date()
            open_price = float(values["1. open"])
            high_price = float(values["2. high"])
            low_price = float(values["3. low"])
            close_price = float(values["4. close"])
            volume = int(values["6. volume"] if adjusted else values["5. volume"])
            adjusted_close = float(values["5. adjusted close"]) if adjusted else None
            dividend_amount = float(values["7. dividend amount"]) if adjusted else None
            split_coefficient = float(values["8. split coefficient"]) if adjusted else None
        except (KeyError, TypeError, ValueError) as exc:
            raise MarketDataResponseError(
                f"Alpha Vantage JSON has an invalid daily value for {timestamp}"
            ) from exc
        numeric_values = (open_price, high_price, low_price, close_price)
        if adjusted:
            numeric_values += (adjusted_close, dividend_amount, split_coefficient)
        if not all(math.isfinite(value) for value in numeric_values):
            raise MarketDataResponseError(
                f"Alpha Vantage JSON has a non-finite price for {timestamp}"
            )
        rows.append(
            _price_row(
                symbol=symbol,
                trade_date=trade_date,
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
                snapshot=snapshot,
                adjusted_close=adjusted_close,
                dividend_amount=dividend_amount,
                split_coefficient=split_coefficient,
                adjusted=adjusted,
            )
        )
    return pl.DataFrame(rows, strict=False, infer_schema_length=None).sort("date")


def _bundle_from_snapshot(
    symbol: str, snapshot: MarketSnapshot, *, adjusted: bool
) -> MarketPriceBundle:
    prices = (
        parse_daily_json(symbol, snapshot, adjusted=adjusted)
        if snapshot.raw.lstrip().startswith(b"{")
        else parse_daily_csv(symbol, snapshot, adjusted=adjusted)
    )
    return MarketPriceBundle(
        symbol=symbol,
        provider=PROVIDER,
        price_basis=ADJUSTED_PRICE_BASIS if adjusted else RAW_PRICE_BASIS,
        currency="USD",
        availability_policy=AVAILABILITY_POLICY,
        prices=prices,
        snapshot=snapshot,
    )


def _normalize_symbol(symbol: str) -> str:
    normalized = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.-]{1,20}", normalized):
        raise MarketDataResponseError(f"unsupported market symbol: {symbol!r}")
    return normalized


def _build_url(
    symbol: str, *, api_key: str | None, outputsize: str, function: str
) -> str:
    parameters = {
        "function": function,
        "symbol": symbol,
        "outputsize": outputsize,
    }
    if api_key is not None:
        parameters["apikey"] = api_key
    return f"{API_URL}?{urllib.parse.urlencode(parameters)}"


def _raise_for_provider_error(raw: bytes) -> None:
    stripped = raw.lstrip()
    if not stripped.startswith(b"{"):
        return
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketDataResponseError("Alpha Vantage returned malformed JSON") from exc
    if not isinstance(payload, dict):
        raise MarketDataResponseError("Alpha Vantage returned an unexpected response")
    message = next(
        (str(payload[key]) for key in ("Error Message", "Information", "Note") if payload.get(key)),
        None,
    )
    if message:
        raise MarketDataResponseError(message)


def _price_row(
    *,
    symbol: str,
    trade_date: date,
    open_price: float,
    high_price: float,
    low_price: float,
    close_price: float,
    volume: int,
    snapshot: MarketSnapshot,
    adjusted_close: float | None = None,
    dividend_amount: float | None = None,
    split_coefficient: float | None = None,
    adjusted: bool = False,
) -> dict[str, object]:
    function = ADJUSTED_FUNCTION if adjusted else RAW_FUNCTION
    price_basis = ADJUSTED_PRICE_BASIS if adjusted else RAW_PRICE_BASIS
    return {
        "symbol": symbol,
        "date": trade_date,
        "open": open_price,
        "high": high_price,
        "low": low_price,
        "close": close_price,
        "adjusted_close": adjusted_close,
        "volume": volume,
        "dividend_amount": dividend_amount,
        "split_coefficient": split_coefficient,
        "currency": "USD",
        "price_basis": price_basis,
        "provider": PROVIDER,
        "source": f"{PROVIDER}:{function}",
        "source_url": snapshot.url,
        "source_hash": snapshot.sha256,
        "observed_at": snapshot.observed_at,
        "availability_policy": AVAILABILITY_POLICY,
    }


def _is_fresh(snapshot: MarketSnapshot, max_age: timedelta) -> bool:
    try:
        observed_at = datetime.fromisoformat(snapshot.observed_at)
    except ValueError as exc:
        raise MarketDataResponseError(
            f"cached market response has an invalid observed_at timestamp: {snapshot.path}"
        ) from exc
    if observed_at.tzinfo is None:
        raise MarketDataResponseError(
            f"cached market response has a timezone-naive observed_at timestamp: {snapshot.path}"
        )
    return datetime.now(UTC) - observed_at <= max_age


def _atomic_write(path: Path, content: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
