from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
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

DIRECTORY_URL = "https://apimedia.tiingo.com/docs/tiingo/daily/supported_tickers.zip"
SEARCH_URL = "https://api.tiingo.com/tiingo/utilities/search"
METADATA_URL = "https://api.tiingo.com/tiingo/daily"
PROVIDER = "tiingo"
US_PRIMARY_EXCHANGES = {"NYSE", "NASDAQ", "AMEX", "NYSE ARCA"}
TICKER_PATTERN = re.compile(r"[A-Z][A-Z0-9-]{0,9}")
Transport = Callable[[str, dict[str, str], float], bytes]


@dataclass(frozen=True)
class DirectorySnapshot:
    raw: bytes
    observed_at: str
    sha256: str
    path: Path
    url: str
    cache_hit: bool


@dataclass(frozen=True)
class DirectoryBundle:
    listings: pl.DataFrame
    snapshot: DirectorySnapshot

    @property
    def feed_as_of(self) -> date:
        value = self.listings["end_date"].max()
        if not isinstance(value, date):
            raise MarketDataResponseError("Tiingo directory has no feed date")
        return value


@dataclass(frozen=True)
class SearchSnapshot:
    raw: bytes
    ticker: str
    observed_at: str
    sha256: str
    path: Path
    url: str
    cache_hit: bool


@dataclass(frozen=True)
class MetadataSnapshot:
    raw: bytes
    ticker: str
    observed_at: str
    sha256: str
    path: Path
    url: str
    cache_hit: bool


class TiingoDirectoryClient:
    """Official public coverage directory with immutable, verified ZIP archives."""

    def __init__(
        self,
        runtime_root: Path,
        *,
        transport: Transport | None = None,
        timeout: float = 45.0,
    ) -> None:
        self.cache_root = runtime_root.resolve() / "raw" / "listings" / PROVIDER / "directory"
        self.transport = transport or self._urlopen_transport
        self.timeout = timeout

    def fetch(self, *, refresh: bool = False, offline: bool = False) -> DirectoryBundle:
        metadata_path = self.cache_root / "latest.meta.json"
        cached = self._read_cached(metadata_path) or self._read_imported_snapshot()
        if cached and (offline or not refresh):
            snapshot = DirectorySnapshot(**{**cached.__dict__, "cache_hit": True})
            return DirectoryBundle(parse_supported_tickers_zip(snapshot), snapshot)
        if offline:
            raise MarketDataTransportError("no cached Tiingo supported-tickers directory exists")
        try:
            raw = self.transport(
                DIRECTORY_URL,
                {"Accept": "application/zip", "User-Agent": "Atlas/0.16 local-research"},
                self.timeout,
            )
        except urllib.error.HTTPError as exc:
            raise MarketDataTransportError(
                f"Tiingo directory request failed with HTTP {exc.code}"
            ) from exc
        except (OSError, urllib.error.URLError) as exc:
            raise MarketDataTransportError(
                f"Tiingo directory request failed with {type(exc).__name__}"
            ) from exc
        observed_at = datetime.now(UTC).isoformat()
        digest = hashlib.sha256(raw).hexdigest()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        self.cache_root.mkdir(parents=True, exist_ok=True)
        path = self.cache_root / f"{stamp}-{digest[:12]}.zip"
        _atomic_write(path, raw)
        metadata = {
            "observed_at": observed_at,
            "sha256": digest,
            "snapshot_file": path.name,
            "url": DIRECTORY_URL,
        }
        _atomic_write(metadata_path, json.dumps(metadata, indent=2, sort_keys=True).encode())
        snapshot = DirectorySnapshot(raw, observed_at, digest, path, DIRECTORY_URL, False)
        return DirectoryBundle(parse_supported_tickers_zip(snapshot), snapshot)

    def _read_cached(self, metadata_path: Path) -> DirectorySnapshot | None:
        if not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text("utf-8"))
            root = metadata_path.parent.resolve()
            path = (root / metadata["snapshot_file"]).resolve()
            if path.parent != root or path.suffix != ".zip":
                raise MarketDataResponseError(f"unsafe Tiingo directory path: {path}")
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != metadata["sha256"]:
                raise MarketDataResponseError("cached Tiingo directory failed hash verification")
            return DirectorySnapshot(
                raw,
                str(metadata["observed_at"]),
                digest,
                path,
                str(metadata["url"]),
                True,
            )
        except (KeyError, OSError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
            raise MarketDataResponseError("invalid Tiingo directory cache metadata") from exc

    def _read_imported_snapshot(self) -> DirectorySnapshot | None:
        """Reuse a manually archived official ZIP whose filename is its SHA-256."""

        import_root = self.cache_root.parent
        if not import_root.is_dir():
            return None
        candidates: list[tuple[int, Path, bytes, str]] = []
        for path in import_root.glob("*.zip"):
            if not re.fullmatch(r"[0-9a-f]{64}\.zip", path.name):
                continue
            try:
                raw = path.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                modified_ns = path.stat().st_mtime_ns
            except OSError as exc:
                raise MarketDataResponseError(
                    f"cannot read imported Tiingo directory snapshot: {path}"
                ) from exc
            if digest != path.stem:
                raise MarketDataResponseError(
                    f"imported Tiingo directory failed filename hash verification: {path}"
                )
            candidates.append((modified_ns, path, raw, digest))
        if not candidates:
            return None
        modified_ns, path, raw, digest = max(candidates, key=lambda item: item[0])
        observed_at = datetime.fromtimestamp(modified_ns / 1_000_000_000, UTC).isoformat()
        return DirectorySnapshot(raw, observed_at, digest, path, DIRECTORY_URL, True)

    @staticmethod
    def _urlopen_transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()


class TiingoSearchClient:
    """Exact-symbol active/delisted verifier using Tiingo's official search utility."""

    def __init__(
        self,
        runtime_root: Path,
        *,
        api_key: str | None,
        transport: Transport | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.cache_root = runtime_root.resolve() / "raw" / "listings" / PROVIDER / "search"
        self.api_key = api_key.strip() if api_key else None
        self.transport = transport or self._urlopen_transport
        self.timeout = timeout

    def fetch_exact(
        self, ticker: str, *, refresh: bool = False, offline: bool = False
    ) -> tuple[dict[str, object], SearchSnapshot]:
        normalized = ticker.strip().upper()
        if not TICKER_PATTERN.fullmatch(normalized):
            raise MarketDataResponseError(f"unsupported Tiingo search ticker: {ticker!r}")
        public_url = f"{SEARCH_URL}/{urllib.parse.quote(normalized)}"
        root = self.cache_root / normalized
        metadata_path = root / "latest.meta.json"
        cached = self._read_cached(metadata_path)
        if cached and (offline or not refresh):
            snapshot = SearchSnapshot(**{**cached.__dict__, "cache_hit": True})
            return parse_exact_search(snapshot), snapshot
        if offline:
            raise MarketDataTransportError(f"no cached Tiingo search exists for {normalized}")
        if not self.api_key:
            raise MarketDataConfigurationError(
                "TIINGO_API_KEY is required to verify active/delisted status"
            )
        try:
            raw = self.transport(
                public_url,
                {
                    "Accept": "application/json",
                    "Authorization": f"Token {self.api_key}",
                    "User-Agent": "Atlas/0.16 local-research",
                },
                self.timeout,
            )
        except urllib.error.HTTPError as exc:
            raise MarketDataTransportError(
                f"Tiingo search failed for {normalized} with HTTP {exc.code}"
            ) from exc
        except (OSError, urllib.error.URLError) as exc:
            raise MarketDataTransportError(
                f"Tiingo search failed for {normalized} with {type(exc).__name__}"
            ) from exc
        observed_at = datetime.now(UTC).isoformat()
        digest = hashlib.sha256(raw).hexdigest()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{stamp}-{digest[:12]}.json"
        _atomic_write(path, raw)
        metadata = {
            "observed_at": observed_at,
            "sha256": digest,
            "snapshot_file": path.name,
            "ticker": normalized,
            "url": public_url,
        }
        _atomic_write(metadata_path, json.dumps(metadata, indent=2, sort_keys=True).encode())
        snapshot = SearchSnapshot(raw, normalized, observed_at, digest, path, public_url, False)
        return parse_exact_search(snapshot), snapshot

    def _read_cached(self, metadata_path: Path) -> SearchSnapshot | None:
        if not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text("utf-8"))
            root = metadata_path.parent.resolve()
            path = (root / metadata["snapshot_file"]).resolve()
            if path.parent != root or path.suffix != ".json":
                raise MarketDataResponseError(f"unsafe Tiingo search path: {path}")
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != metadata["sha256"]:
                raise MarketDataResponseError("cached Tiingo search failed hash verification")
            return SearchSnapshot(
                raw,
                str(metadata["ticker"]),
                str(metadata["observed_at"]),
                digest,
                path,
                str(metadata["url"]),
                True,
            )
        except (KeyError, OSError, json.JSONDecodeError) as exc:
            raise MarketDataResponseError("invalid Tiingo search cache metadata") from exc

    @staticmethod
    def _urlopen_transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()


class TiingoMetadataClient:
    """Exact EOD security identity and coverage, including historical delistings."""

    def __init__(
        self,
        runtime_root: Path,
        *,
        api_key: str | None,
        transport: Transport | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.cache_root = runtime_root.resolve() / "raw" / "listings" / PROVIDER / "metadata"
        self.api_key = api_key.strip() if api_key else None
        self.transport = transport or self._urlopen_transport
        self.timeout = timeout

    def fetch_exact(
        self,
        ticker: str,
        *,
        feed_as_of: date,
        refresh: bool = False,
        offline: bool = False,
    ) -> tuple[dict[str, object], MetadataSnapshot]:
        normalized = ticker.strip().upper()
        if not TICKER_PATTERN.fullmatch(normalized):
            raise MarketDataResponseError(f"unsupported Tiingo metadata ticker: {ticker!r}")
        public_url = f"{METADATA_URL}/{urllib.parse.quote(normalized)}"
        root = self.cache_root / normalized
        metadata_path = root / "latest.meta.json"
        cached = self._read_cached(metadata_path)
        if cached and (offline or not refresh):
            snapshot = MetadataSnapshot(**{**cached.__dict__, "cache_hit": True})
            return verify_ticker_metadata(snapshot, feed_as_of=feed_as_of), snapshot
        if offline:
            raise MarketDataTransportError(f"no cached Tiingo metadata exists for {normalized}")
        if not self.api_key:
            raise MarketDataConfigurationError(
                "TIINGO_API_KEY is required to verify security lifecycle metadata"
            )
        try:
            raw = self.transport(
                public_url,
                {
                    "Accept": "application/json",
                    "Authorization": f"Token {self.api_key}",
                    "User-Agent": "Atlas/0.16 local-research",
                },
                self.timeout,
            )
        except urllib.error.HTTPError as exc:
            raise MarketDataTransportError(
                f"Tiingo metadata failed for {normalized} with HTTP {exc.code}"
            ) from exc
        except (OSError, urllib.error.URLError) as exc:
            raise MarketDataTransportError(
                f"Tiingo metadata failed for {normalized} with {type(exc).__name__}"
            ) from exc
        observed_at = datetime.now(UTC).isoformat()
        digest = hashlib.sha256(raw).hexdigest()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{stamp}-{digest[:12]}.json"
        _atomic_write(path, raw)
        metadata = {
            "observed_at": observed_at,
            "sha256": digest,
            "snapshot_file": path.name,
            "ticker": normalized,
            "url": public_url,
        }
        _atomic_write(metadata_path, json.dumps(metadata, indent=2, sort_keys=True).encode())
        snapshot = MetadataSnapshot(raw, normalized, observed_at, digest, path, public_url, False)
        return verify_ticker_metadata(snapshot, feed_as_of=feed_as_of), snapshot

    def _read_cached(self, metadata_path: Path) -> MetadataSnapshot | None:
        if not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text("utf-8"))
            root = metadata_path.parent.resolve()
            path = (root / metadata["snapshot_file"]).resolve()
            if path.parent != root or path.suffix != ".json":
                raise MarketDataResponseError(f"unsafe Tiingo metadata path: {path}")
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != metadata["sha256"]:
                raise MarketDataResponseError("cached Tiingo metadata failed hash verification")
            return MetadataSnapshot(
                raw,
                str(metadata["ticker"]),
                str(metadata["observed_at"]),
                digest,
                path,
                str(metadata["url"]),
                True,
            )
        except (KeyError, OSError, json.JSONDecodeError) as exc:
            raise MarketDataResponseError("invalid Tiingo metadata cache") from exc

    @staticmethod
    def _urlopen_transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()


def parse_supported_tickers_zip(snapshot: DirectorySnapshot) -> pl.DataFrame:
    try:
        with zipfile.ZipFile(io.BytesIO(snapshot.raw)) as archive:
            names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if len(names) != 1:
                raise MarketDataResponseError("Tiingo directory ZIP must contain one CSV")
            text = archive.read(names[0]).decode("utf-8-sig")
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError) as exc:
        raise MarketDataResponseError("Tiingo directory is not a valid UTF-8 ZIP") from exc
    reader = csv.DictReader(io.StringIO(text))
    required = {"ticker", "exchange", "assetType", "priceCurrency", "startDate", "endDate"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise MarketDataResponseError("Tiingo directory is missing coverage columns")
    rows: list[dict[str, object]] = []
    observed = _utc_naive(snapshot.observed_at)
    for line, row in enumerate(reader, start=2):
        try:
            start = date.fromisoformat(str(row["startDate"]))
            end = date.fromisoformat(str(row["endDate"]))
        except (KeyError, ValueError) as exc:
            raise MarketDataResponseError(
                f"Tiingo directory has an invalid coverage date on line {line}"
            ) from exc
        if start > end:
            raise MarketDataResponseError(f"Tiingo directory has reversed coverage on line {line}")
        rows.append(
            {
                "symbol": str(row["ticker"]).strip().upper(),
                "exchange": str(row["exchange"]).strip().upper(),
                "asset_type": str(row["assetType"]).strip(),
                "currency": str(row["priceCurrency"]).strip().upper(),
                "start_date": start,
                "end_date": end,
                "observed_at": observed,
                "source_hash": snapshot.sha256,
                "source_url": snapshot.url,
                "source_reference": f"{snapshot.path.as_posix()}#{line}",
            }
        )
    frame = pl.DataFrame(rows, strict=False, infer_schema_length=None)
    if frame.is_empty():
        raise MarketDataResponseError("Tiingo directory contains no coverage rows")
    return frame.unique(
        subset=[
            "symbol",
            "exchange",
            "asset_type",
            "currency",
            "start_date",
            "end_date",
        ],
        keep="first",
        maintain_order=True,
    ).sort(["symbol", "start_date", "end_date"])


def build_historical_cohort(
    directory: DirectoryBundle,
    *,
    formation_date: date,
    sample_size: int,
    seed: str,
    exchanges: set[str] | None = None,
) -> pl.DataFrame:
    if sample_size < 2 or not seed.strip():
        raise MarketDataResponseError("historical cohort requires sample_size >= 2 and a seed")
    allowed = exchanges or US_PRIMARY_EXCHANGES
    eligible = directory.listings.filter(
        pl.col("exchange").is_in(sorted(allowed))
        & (pl.col("asset_type") == "Stock")
        & (pl.col("currency") == "USD")
        & (pl.col("start_date") <= pl.lit(formation_date))
        & (pl.col("end_date") >= pl.lit(formation_date))
    )
    unambiguous_symbols = (
        directory.listings.group_by("symbol").len().filter(pl.col("len") == 1)[
            "symbol"
        ].to_list()
    )
    eligible = eligible.filter(pl.col("symbol").is_in(unambiguous_symbols))
    rows = [
        row
        for row in eligible.iter_rows(named=True)
        if TICKER_PATTERN.fullmatch(str(row["symbol"]))
        and "-P-" not in str(row["symbol"])
    ]
    if len(rows) < sample_size:
        raise MarketDataResponseError(
            f"only {len(rows)} eligible symbols exist for a sample of {sample_size}"
        )
    ranked = sorted(
        rows,
        key=lambda row: (
            hashlib.sha256(
                f"{seed}|{row['symbol']}|{row['start_date'].isoformat()}".encode()
            ).hexdigest(),
            str(row["symbol"]),
        ),
    )[:sample_size]
    return pl.DataFrame(ranked, strict=False, infer_schema_length=None).with_columns(
        pl.lit(formation_date).alias("formation_date"),
        pl.lit(seed).alias("cohort_seed"),
        pl.int_range(1, sample_size + 1, eager=True).alias("sample_rank"),
    )


def parse_exact_search(snapshot: SearchSnapshot) -> dict[str, object]:
    try:
        payload = json.loads(snapshot.raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketDataResponseError("Tiingo search returned malformed JSON") from exc
    if isinstance(payload, dict):
        message = str(payload.get("detail") or payload.get("message") or payload)
        raise MarketDataResponseError(f"Tiingo search error for {snapshot.ticker}: {message}")
    if not isinstance(payload, list):
        raise MarketDataResponseError("Tiingo search response is not an array")
    exact = [
        item
        for item in payload
        if isinstance(item, dict)
        and str(item.get("ticker", "")).upper() == snapshot.ticker
        and str(item.get("assetType", "")) == "Stock"
        and str(item.get("countryCode", "")).upper() == "US"
    ]
    if len(exact) != 1:
        raise MarketDataResponseError(
            f"Tiingo search expected one exact Stock row for {snapshot.ticker}, got {len(exact)}"
        )
    row = exact[0]
    if not isinstance(row.get("isActive"), bool):
        raise MarketDataResponseError("Tiingo search exact row lacks boolean isActive")
    return {
        "symbol": snapshot.ticker,
        "name": str(row.get("name") or "").strip(),
        "asset_type": "Stock",
        "country_code": "US",
        "is_active": bool(row["isActive"]),
        "perma_ticker": str(row.get("permaTicker") or "").strip() or None,
        "open_figi": str(row.get("openFIGIComposite") or "").strip() or None,
        "observed_at": _utc_naive(snapshot.observed_at),
        "source_hash": snapshot.sha256,
        "source_url": snapshot.url,
        "source_reference": snapshot.path.as_posix(),
    }


def verify_ticker_metadata(
    snapshot: MetadataSnapshot, *, feed_as_of: date
) -> dict[str, object]:
    try:
        payload = json.loads(snapshot.raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketDataResponseError("Tiingo metadata returned malformed JSON") from exc
    if not isinstance(payload, dict):
        raise MarketDataResponseError("Tiingo metadata response is not an object")
    if payload.get("detail") or payload.get("message") or payload.get("error"):
        message = str(payload.get("detail") or payload.get("message") or payload.get("error"))
        raise MarketDataResponseError(f"Tiingo metadata error for {snapshot.ticker}: {message}")
    try:
        ticker = str(payload["ticker"]).strip().upper()
        name = str(payload["name"]).strip()
        description = str(payload.get("description") or "").strip()
        start_date = date.fromisoformat(str(payload["startDate"]))
        end_date = date.fromisoformat(str(payload["endDate"]))
        exchange_code = str(payload["exchangeCode"]).strip().upper()
    except (KeyError, ValueError) as exc:
        raise MarketDataResponseError(
            f"Tiingo metadata lacks required identity fields for {snapshot.ticker}"
        ) from exc
    if ticker != snapshot.ticker or not name or not exchange_code or start_date > end_date:
        raise MarketDataResponseError(
            f"Tiingo metadata identity is invalid for {snapshot.ticker}"
        )
    is_active = end_date >= feed_as_of
    delisted_marker = description.upper().startswith("DELISTED")
    if is_active and delisted_marker:
        raise MarketDataResponseError(
            f"Tiingo metadata conflicts on active status for {snapshot.ticker}"
        )
    inactive_gap_days = (feed_as_of - end_date).days if not is_active else 0
    if not is_active and inactive_gap_days < 30:
        raise MarketDataResponseError(
            f"Tiingo metadata status is too recent to classify safely for {snapshot.ticker}"
        )
    return {
        "symbol": ticker,
        "name": name,
        "asset_type": "Stock",
        "is_active": is_active,
        "metadata_start_date": start_date,
        "metadata_end_date": end_date,
        "exchange_code": exchange_code,
        "delisted_marker": delisted_marker,
        "inactive_gap_days": inactive_gap_days,
        "status_evidence": (
            "exact_metadata_current_through_feed"
            if is_active
            else (
                "exact_metadata_delisted_marker_and_ended_coverage"
                if delisted_marker
                else "exact_metadata_ended_coverage_older_than_30_days"
            )
        ),
        "observed_at": _utc_naive(snapshot.observed_at),
        "source_hash": snapshot.sha256,
        "source_url": snapshot.url,
        "source_reference": snapshot.path.as_posix(),
    }


def verified_cohort_to_listing_frames(
    cohort: pl.DataFrame, verifications: list[dict[str, object]]
) -> tuple[pl.DataFrame, pl.DataFrame]:
    by_symbol = {str(row["symbol"]): row for row in verifications}
    if set(by_symbol) != set(cohort["symbol"].to_list()):
        raise MarketDataResponseError("cohort verification symbols do not match the sample")
    rows: list[dict[str, object]] = []
    for coverage in cohort.iter_rows(named=True):
        symbol = str(coverage["symbol"])
        verification = by_symbol[symbol]
        if verification.get("exchange_code") not in (None, coverage["exchange"]):
            raise MarketDataResponseError(
                f"cohort exchange conflicts with metadata for {symbol}"
            )
        if verification.get("metadata_end_date") not in (None, coverage["end_date"]):
            raise MarketDataResponseError(
                f"cohort coverage end conflicts with metadata for {symbol}"
            )
        active = bool(verification["is_active"])
        combined_hash = hashlib.sha256(
            f"{coverage['source_hash']}|{verification['source_hash']}".encode()
        ).hexdigest()
        rows.append(
            {
                "symbol": symbol,
                "name": str(verification["name"] or symbol),
                "exchange": str(coverage["exchange"]),
                "asset_type": "Stock",
                "listing_date": coverage["formation_date"],
                "delisting_date": (
                    None
                    if active
                    else verification.get("metadata_end_date", coverage["end_date"])
                ),
                "status": "active" if active else "delisted",
                "listing_as_of_date": cohort["end_date"].max(),
                "observed_at": max(coverage["observed_at"], verification["observed_at"]),
                "source_hash": combined_hash,
                "source_url": str(verification["source_url"]),
                "source_reference": (
                    f"{coverage['source_reference']}|{verification['source_reference']}"
                ),
            }
        )
    frame = pl.DataFrame(rows, strict=False, infer_schema_length=None)
    return frame.filter(pl.col("status") == "active"), frame.filter(
        pl.col("status") == "delisted"
    )


def _utc_naive(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise MarketDataResponseError("Tiingo snapshot observed_at must include a timezone")
    return parsed.astimezone(UTC).replace(tzinfo=None)


def _atomic_write(path: Path, content: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
