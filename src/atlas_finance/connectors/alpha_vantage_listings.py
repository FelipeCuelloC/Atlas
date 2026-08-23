from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl

from atlas_finance.connectors.market_data import (
    MarketDataConfigurationError,
    MarketDataResponseError,
    MarketDataTransportError,
)

API_URL = "https://www.alphavantage.co/query"
FUNCTION = "LISTING_STATUS"
PROVIDER = "alpha_vantage"
STATES = {"active", "delisted"}
SYMBOL_PATTERN = re.compile(r"[A-Z0-9.^-]{1,20}")

Transport = Callable[[str, dict[str, str], float], bytes]


@dataclass(frozen=True)
class ListingSnapshot:
    raw: bytes
    state: str
    as_of_date: date
    observed_at: str
    sha256: str
    path: Path
    url: str
    cache_hit: bool


@dataclass(frozen=True)
class ListingBundle:
    listings: pl.DataFrame
    snapshot: ListingSnapshot


class AlphaVantageListingClient:
    """Listing lifecycle adapter with secret-free, hash-verified raw snapshots."""

    def __init__(
        self,
        runtime_root: Path,
        *,
        api_key: str | None,
        transport: Transport | None = None,
        timeout: float = 45.0,
    ) -> None:
        self.cache_root = runtime_root.resolve() / "raw" / "listings" / PROVIDER
        self.api_key = api_key.strip() if api_key else None
        self.transport = transport or self._urlopen_transport
        self.timeout = timeout

    def fetch(
        self,
        *,
        state: str,
        as_of_date: date,
        refresh: bool = False,
        offline: bool = False,
    ) -> ListingBundle:
        normalized_state = state.strip().lower()
        if normalized_state not in STATES:
            raise MarketDataResponseError(f"unsupported listing state: {state!r}")
        if as_of_date <= date(2010, 1, 1):
            raise MarketDataResponseError(
                "Alpha Vantage listing history requires a date later than 2010-01-01"
            )

        public_url = _build_url(normalized_state, as_of_date=as_of_date, api_key=None)
        cache_dir = self.cache_root / as_of_date.isoformat() / normalized_state
        metadata_path = cache_dir / "latest.meta.json"
        cached = self._read_cached_snapshot(metadata_path)
        if cached and cached.url != public_url:
            raise MarketDataResponseError("cached listing URL does not match the request")
        if cached and (offline or not refresh):
            snapshot = ListingSnapshot(**{**cached.__dict__, "cache_hit": True})
            return ListingBundle(parse_listing_csv(snapshot), snapshot)
        if offline:
            raise MarketDataTransportError(
                f"no cached {normalized_state} listing snapshot exists for {as_of_date}"
            )
        if not self.api_key:
            raise MarketDataConfigurationError(
                "ALPHA_VANTAGE_API_KEY is required for listing history; "
                "use --offline after a verified cache exists"
            )

        request_url = _build_url(
            normalized_state, as_of_date=as_of_date, api_key=self.api_key
        )
        try:
            raw = self.transport(
                request_url,
                {"Accept": "text/csv", "User-Agent": "Atlas/0.16 local-research"},
                self.timeout,
            )
        except urllib.error.HTTPError as exc:
            raise MarketDataTransportError(
                f"Alpha Vantage listing request failed with HTTP {exc.code}"
            ) from exc
        except (OSError, urllib.error.URLError) as exc:
            raise MarketDataTransportError(
                f"Alpha Vantage listing request failed with {type(exc).__name__}"
            ) from exc

        observed_at = datetime.now(UTC).isoformat()
        digest = hashlib.sha256(raw).hexdigest()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        cache_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = cache_dir / f"{stamp}-{digest[:12]}.csv"
        _atomic_write(snapshot_path, raw)
        metadata = {
            "as_of_date": as_of_date.isoformat(),
            "observed_at": observed_at,
            "sha256": digest,
            "snapshot_file": snapshot_path.name,
            "state": normalized_state,
            "url": public_url,
        }
        _atomic_write(metadata_path, json.dumps(metadata, indent=2, sort_keys=True).encode())
        snapshot = ListingSnapshot(
            raw=raw,
            state=normalized_state,
            as_of_date=as_of_date,
            observed_at=observed_at,
            sha256=digest,
            path=snapshot_path,
            url=public_url,
            cache_hit=False,
        )
        listings = parse_listing_csv(snapshot)
        return ListingBundle(listings, snapshot)

    def _read_cached_snapshot(self, metadata_path: Path) -> ListingSnapshot | None:
        if not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text("utf-8"))
            cache_dir = metadata_path.parent.resolve()
            snapshot_path = (cache_dir / metadata["snapshot_file"]).resolve()
            if snapshot_path.parent != cache_dir or snapshot_path.suffix != ".csv":
                raise MarketDataResponseError(
                    f"unsafe listing cache snapshot path: {snapshot_path}"
                )
            raw = snapshot_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != metadata["sha256"]:
                raise MarketDataResponseError(
                    f"cached listing response failed hash verification: {snapshot_path}"
                )
            return ListingSnapshot(
                raw=raw,
                state=str(metadata["state"]),
                as_of_date=date.fromisoformat(str(metadata["as_of_date"])),
                observed_at=str(metadata["observed_at"]),
                sha256=digest,
                path=snapshot_path,
                url=str(metadata["url"]),
                cache_hit=True,
            )
        except (KeyError, OSError, ValueError, json.JSONDecodeError) as exc:
            raise MarketDataResponseError(
                f"invalid listing cache metadata: {metadata_path}"
            ) from exc

    @staticmethod
    def _urlopen_transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()


def parse_listing_csv(snapshot: ListingSnapshot) -> pl.DataFrame:
    try:
        text = snapshot.raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MarketDataResponseError("listing response is not UTF-8 CSV") from exc
    if text.lstrip().startswith("{"):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise MarketDataResponseError("listing provider returned malformed JSON") from exc
        message = next(
            (
                str(payload[key])
                for key in ("Error Message", "Information", "Note")
                if payload.get(key)
            ),
            None,
        )
        raise MarketDataResponseError(message or "listing provider returned JSON instead of CSV")

    reader = csv.DictReader(io.StringIO(text))
    required = {
        "symbol",
        "name",
        "exchange",
        "assetType",
        "ipoDate",
        "delistingDate",
        "status",
    }
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise MarketDataResponseError("listing CSV is missing required lifecycle columns")

    rows: list[dict[str, object]] = []
    for line_number, row in enumerate(reader, start=2):
        symbol = str(row.get("symbol") or "").strip().upper()
        name = str(row.get("name") or "").strip()
        exchange = str(row.get("exchange") or "").strip().upper()
        asset_type = str(row.get("assetType") or "").strip()
        status = str(row.get("status") or "").strip().lower()
        try:
            listing_date = _optional_date(row.get("ipoDate"))
            delisting_date = _optional_date(row.get("delistingDate"))
        except ValueError as exc:
            raise MarketDataResponseError(
                f"listing CSV has an invalid date on line {line_number}"
            ) from exc
        if not SYMBOL_PATTERN.fullmatch(symbol):
            raise MarketDataResponseError(
                f"listing CSV has an invalid symbol on line {line_number}"
            )
        if not name or not exchange or asset_type not in {"Stock", "ETF"}:
            raise MarketDataResponseError(
                f"listing CSV has incomplete identity fields on line {line_number}"
            )
        if status not in STATES or status != snapshot.state:
            raise MarketDataResponseError(
                f"listing CSV status conflicts with request on line {line_number}"
            )
        if listing_date and delisting_date and listing_date > delisting_date:
            raise MarketDataResponseError(
                f"listing CSV has a reversed lifecycle on line {line_number}"
            )
        if status == "active" and delisting_date is not None:
            raise MarketDataResponseError(
                f"active listing has a delisting date on line {line_number}"
            )
        if status == "delisted" and delisting_date is None:
            raise MarketDataResponseError(
                f"delisted listing lacks a delisting date on line {line_number}"
            )
        rows.append(
            {
                "symbol": symbol,
                "name": name,
                "exchange": exchange,
                "asset_type": asset_type,
                "listing_date": listing_date,
                "delisting_date": delisting_date,
                "status": status,
                "listing_as_of_date": snapshot.as_of_date,
                "observed_at": _utc_naive(snapshot.observed_at),
                "source_hash": snapshot.sha256,
                "source_url": snapshot.url,
                "source_reference": f"{snapshot.path.as_posix()}#{symbol}:{line_number}",
            }
        )
    if not rows:
        raise MarketDataResponseError("listing CSV contains no lifecycle rows")
    frame = pl.DataFrame(rows, strict=False, infer_schema_length=None)
    duplicates = frame.group_by(["symbol", "listing_date"]).len().filter(pl.col("len") > 1)
    if not duplicates.is_empty():
        raise MarketDataResponseError("listing CSV has duplicate symbol-lifecycle rows")
    return frame.sort(["symbol", "listing_date"])


def _optional_date(value: object) -> date | None:
    text = str(value or "").strip()
    if not text or text.lower() in {"null", "none", "n/a"}:
        return None
    return date.fromisoformat(text)


def _utc_naive(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise MarketDataResponseError("listing observed_at must include a timezone")
    return parsed.astimezone(UTC).replace(tzinfo=None)


def _build_url(state: str, *, as_of_date: date, api_key: str | None) -> str:
    parameters = {
        "function": FUNCTION,
        "date": as_of_date.isoformat(),
        "state": state,
    }
    if api_key is not None:
        parameters["apikey"] = api_key
    return f"{API_URL}?{urllib.parse.urlencode(parameters)}"


def _atomic_write(path: Path, content: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
