from __future__ import annotations

import hashlib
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
    MarketDataConfigurationError,
    MarketDataResponseError,
    MarketDataTransportError,
    MarketPriceBundle,
    MarketSnapshot,
)

API_ROOT = "https://api.tiingo.com/tiingo/daily"
PROVIDER = "tiingo"
PRODUCT = "EOD"
DEFAULT_START_DATE = date(2000, 1, 1)

Transport = Callable[[str, dict[str, str], float], bytes]


class TiingoClient:
    """Official Tiingo EOD adapter with verified immutable local snapshots."""

    def __init__(
        self,
        runtime_root: Path,
        *,
        api_key: str | None,
        transport: Transport | None = None,
        timeout: float = 30.0,
        start_date: date = DEFAULT_START_DATE,
    ) -> None:
        self.cache_root = runtime_root.resolve() / "raw" / "market" / PROVIDER
        self.api_key = api_key.strip() if api_key else None
        self.transport = transport or self._urlopen_transport
        self.timeout = timeout
        self.start_date = start_date

    def fetch_daily(
        self,
        symbol: str,
        *,
        refresh: bool = False,
        offline: bool = False,
    ) -> MarketPriceBundle:
        normalized = _normalize_symbol(symbol)
        public_url = _build_url(normalized, start_date=self.start_date)
        cache_dir = self.cache_root / f"eod-{normalized}-{self.start_date.isoformat()}"
        metadata_path = cache_dir / "latest.meta.json"
        cached = self._read_cached_snapshot(metadata_path)
        if cached and cached.url != public_url:
            raise MarketDataResponseError(
                f"cached Tiingo response URL does not match requested symbol {normalized}"
            )
        if cached and (offline or (not refresh and _is_fresh(cached, timedelta(hours=20)))):
            snapshot = MarketSnapshot(**{**cached.__dict__, "cache_hit": True})
            return _bundle_from_snapshot(normalized, snapshot)
        if offline:
            raise MarketDataTransportError(
                f"no cached Tiingo EOD response is available for {normalized}"
            )
        if not self.api_key:
            raise MarketDataConfigurationError(
                "TIINGO_API_KEY is required for live prices; use --offline after a cache exists"
            )

        headers = {
            "Accept": "application/json",
            "Authorization": f"Token {self.api_key}",
            "User-Agent": "Atlas/0.3 local-research",
        }
        try:
            raw = self.transport(public_url, headers, self.timeout)
        except urllib.error.HTTPError as exc:
            raise MarketDataTransportError(
                f"Tiingo request failed for {normalized} with HTTP {exc.code}"
            ) from exc
        except (OSError, urllib.error.URLError) as exc:
            raise MarketDataTransportError(
                f"Tiingo request failed for {normalized} with {type(exc).__name__}"
            ) from exc
        _raise_for_provider_error(raw)

        observed_at = datetime.now(UTC).isoformat()
        digest = hashlib.sha256(raw).hexdigest()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        cache_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = cache_dir / f"{stamp}-{digest[:12]}.json"
        _atomic_write(snapshot_path, raw)
        metadata = {
            "url": public_url,
            "observed_at": observed_at,
            "sha256": digest,
            "snapshot_file": snapshot_path.name,
        }
        _atomic_write(metadata_path, json.dumps(metadata, indent=2, sort_keys=True).encode())
        snapshot = MarketSnapshot(raw, public_url, observed_at, digest, snapshot_path, False)
        return _bundle_from_snapshot(normalized, snapshot)

    def _read_cached_snapshot(self, metadata_path: Path) -> MarketSnapshot | None:
        if not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text("utf-8"))
            cache_dir = metadata_path.parent.resolve()
            snapshot_path = (cache_dir / metadata["snapshot_file"]).resolve()
            if snapshot_path.parent != cache_dir or snapshot_path.suffix != ".json":
                raise MarketDataResponseError(
                    f"unsafe Tiingo cache snapshot path: {snapshot_path}"
                )
            raw = snapshot_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != metadata["sha256"]:
                raise MarketDataResponseError(
                    f"cached Tiingo response failed hash verification: {snapshot_path}"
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
                f"invalid Tiingo cache metadata: {metadata_path}"
            ) from exc

    @staticmethod
    def _urlopen_transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()


def parse_eod_json(symbol: str, snapshot: MarketSnapshot) -> pl.DataFrame:
    try:
        payload = json.loads(snapshot.raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketDataResponseError("Tiingo returned malformed EOD JSON") from exc
    if not isinstance(payload, list):
        _raise_for_provider_error(snapshot.raw)
        raise MarketDataResponseError("Tiingo EOD JSON is not an array")
    if not payload:
        raise MarketDataResponseError("Tiingo EOD JSON contains no daily price rows")

    rows: list[dict[str, object]] = []
    for index, values in enumerate(payload, start=1):
        if not isinstance(values, dict):
            raise MarketDataResponseError(f"Tiingo EOD JSON has an invalid row at index {index}")
        try:
            trade_date = date.fromisoformat(str(values["date"])[:10])
            open_price = _finite_float(values["open"])
            high_price = _finite_float(values["high"])
            low_price = _finite_float(values["low"])
            close_price = _finite_float(values["close"])
            adjusted_close = _finite_float(values["adjClose"])
            dividend_amount = _finite_float(values["divCash"])
            split_coefficient = _finite_float(values["splitFactor"])
            raw_volume = _finite_float(values["volume"])
            volume = int(raw_volume)
            if raw_volume != volume or volume < 0:
                raise ValueError("volume must be a non-negative integer")
        except (KeyError, TypeError, ValueError) as exc:
            raise MarketDataResponseError(
                f"Tiingo EOD JSON has an invalid value at row {index}"
            ) from exc
        rows.append(
            {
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
                "price_basis": ADJUSTED_PRICE_BASIS,
                "provider": PROVIDER,
                "source": f"{PROVIDER}:{PRODUCT}",
                "source_url": snapshot.url,
                "source_hash": snapshot.sha256,
                "observed_at": snapshot.observed_at,
                "availability_policy": AVAILABILITY_POLICY,
            }
        )
    return pl.DataFrame(rows, strict=False, infer_schema_length=None).sort("date")


def _bundle_from_snapshot(symbol: str, snapshot: MarketSnapshot) -> MarketPriceBundle:
    return MarketPriceBundle(
        symbol=symbol,
        provider=PROVIDER,
        price_basis=ADJUSTED_PRICE_BASIS,
        currency="USD",
        availability_policy=AVAILABILITY_POLICY,
        prices=parse_eod_json(symbol, snapshot),
        snapshot=snapshot,
    )


def _build_url(symbol: str, *, start_date: date) -> str:
    parameters = urllib.parse.urlencode(
        {"startDate": start_date.isoformat(), "resampleFreq": "daily"}
    )
    encoded_symbol = urllib.parse.quote(symbol, safe=".-")
    return f"{API_ROOT}/{encoded_symbol}/prices?{parameters}"


def _normalize_symbol(symbol: str) -> str:
    normalized = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.-]{1,20}", normalized):
        raise MarketDataResponseError(f"unsupported market symbol: {symbol!r}")
    return normalized


def _finite_float(value: object) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("numeric value must be finite")
    return number


def _raise_for_provider_error(raw: bytes) -> None:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketDataResponseError("Tiingo returned malformed JSON") from exc
    if isinstance(payload, list):
        return
    if not isinstance(payload, dict):
        raise MarketDataResponseError("Tiingo returned an unexpected response")
    message = next(
        (str(payload[key]) for key in ("detail", "message", "error") if payload.get(key)),
        "Tiingo returned an error response",
    )
    raise MarketDataResponseError(message)


def _is_fresh(snapshot: MarketSnapshot, max_age: timedelta) -> bool:
    try:
        observed_at = datetime.fromisoformat(snapshot.observed_at)
    except ValueError as exc:
        raise MarketDataResponseError(
            f"cached Tiingo response has an invalid observed_at timestamp: {snapshot.path}"
        ) from exc
    if observed_at.tzinfo is None:
        raise MarketDataResponseError(
            f"cached Tiingo response has a timezone-naive observed_at timestamp: {snapshot.path}"
        )
    return datetime.now(UTC) - observed_at <= max_age


def _atomic_write(path: Path, content: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
