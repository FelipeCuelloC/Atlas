from __future__ import annotations

import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

TICKER_INDEX_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
ALLOWED_FACT_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A", "6-K"}

JsonObject = dict[str, Any]
Transport = Callable[[str, dict[str, str], float], bytes]


class SecError(RuntimeError):
    """Base class for actionable SEC connector errors."""


class SecConfigurationError(SecError):
    pass


class SecTransportError(SecError):
    pass


class SecDataError(SecError):
    pass


class TickerNotFoundError(SecDataError):
    pass


@dataclass(frozen=True)
class SecSnapshot:
    payload: JsonObject
    url: str
    observed_at: str
    sha256: str
    path: Path
    cache_hit: bool


@dataclass(frozen=True)
class SecDocumentSnapshot:
    url: str
    observed_at: str
    sha256: str
    path: Path
    cache_hit: bool


@dataclass(frozen=True)
class CompanyIdentity:
    cik: int
    name: str
    ticker: str
    exchange: str


@dataclass(frozen=True)
class CompanyProfile:
    cik: int
    name: str
    ticker: str
    exchange: str
    entity_type: str
    sic: str
    sic_description: str
    fiscal_year_end: str
    state_of_incorporation: str
    category: str
    source_url: str
    source_hash: str
    observed_at: str


@dataclass(frozen=True)
class RecentFiling:
    cik: int
    accession_number: str
    filing_date: str
    report_date: str | None
    acceptance_datetime: str | None
    form: str
    primary_document: str | None
    description: str | None
    document_url: str | None
    source_url: str
    source_hash: str
    observed_at: str


@dataclass(frozen=True)
class FundamentalFact:
    fact_id: str
    cik: int
    ticker: str
    metric: str
    label: str
    taxonomy: str
    tag: str
    unit: str
    start_date: str | None
    end_date: str
    filed_date: str
    accession_number: str
    form: str
    fiscal_year: int | None
    fiscal_period: str | None
    frame: str | None
    value: float
    source_url: str
    source_hash: str
    observed_at: str


@dataclass(frozen=True)
class CompanyBundle:
    profile: CompanyProfile
    filings: tuple[RecentFiling, ...]
    facts: tuple[FundamentalFact, ...]
    snapshots: tuple[SecSnapshot, ...]


@dataclass(frozen=True)
class MetricSpec:
    metric: str
    label: str
    taxonomy: str
    tags: tuple[str, ...]
    units: tuple[str, ...]


METRIC_SPECS = (
    MetricSpec(
        "revenue",
        "Revenue",
        "us-gaap",
        (
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
        ),
        ("USD",),
    ),
    MetricSpec(
        "operating_income", "Operating income", "us-gaap", ("OperatingIncomeLoss",), ("USD",)
    ),
    MetricSpec("net_income", "Net income", "us-gaap", ("NetIncomeLoss", "ProfitLoss"), ("USD",)),
    MetricSpec("assets", "Assets", "us-gaap", ("Assets",), ("USD",)),
    MetricSpec("liabilities", "Liabilities", "us-gaap", ("Liabilities",), ("USD",)),
    MetricSpec(
        "equity",
        "Stockholders' equity",
        "us-gaap",
        (
            "StockholdersEquity",
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        ),
        ("USD",),
    ),
    MetricSpec(
        "cash",
        "Cash and equivalents",
        "us-gaap",
        (
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ),
        ("USD",),
    ),
    MetricSpec(
        "operating_cash_flow",
        "Operating cash flow",
        "us-gaap",
        ("NetCashProvidedByUsedInOperatingActivities",),
        ("USD",),
    ),
    MetricSpec(
        "capital_expenditures",
        "Capital expenditures",
        "us-gaap",
        (
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        ("USD",),
    ),
    MetricSpec(
        "diluted_eps",
        "Diluted EPS",
        "us-gaap",
        ("EarningsPerShareDiluted",),
        ("USD/shares", "USD / shares"),
    ),
    MetricSpec(
        "shares_outstanding",
        "Shares outstanding",
        "dei",
        ("EntityCommonStockSharesOutstanding",),
        ("shares",),
    ),
)


class SecClient:
    def __init__(
        self,
        runtime_root: Path,
        *,
        user_agent: str | None,
        transport: Transport | None = None,
        timeout: float = 30.0,
        minimum_interval_seconds: float = 0.15,
    ) -> None:
        self.cache_root = runtime_root / "raw" / "sec"
        self.user_agent = user_agent.strip() if user_agent else None
        self.transport = transport or self._urlopen_transport
        self.timeout = timeout
        self.minimum_interval_seconds = minimum_interval_seconds
        self._last_request_at: float | None = None

    def fetch_company_bundle(
        self,
        ticker: str,
        *,
        refresh: bool = False,
        offline: bool = False,
    ) -> CompanyBundle:
        normalized_ticker = ticker.strip().upper()
        if not normalized_ticker:
            raise TickerNotFoundError("ticker cannot be empty")

        ticker_snapshot = self.get_json(
            TICKER_INDEX_URL,
            cache_key="ticker-index",
            max_age=timedelta(days=7),
            refresh=refresh,
            offline=offline,
        )
        identity = resolve_ticker(ticker_snapshot.payload, normalized_ticker)

        submissions_snapshot = self.get_json(
            SUBMISSIONS_URL.format(cik=identity.cik),
            cache_key=f"submissions-{identity.cik:010d}",
            max_age=timedelta(hours=6),
            refresh=refresh,
            offline=offline,
        )
        facts_snapshot = self.get_json(
            COMPANY_FACTS_URL.format(cik=identity.cik),
            cache_key=f"companyfacts-{identity.cik:010d}",
            max_age=timedelta(hours=6),
            refresh=refresh,
            offline=offline,
        )
        profile, filings = parse_submissions(submissions_snapshot, identity)
        facts = parse_company_facts(facts_snapshot, identity)
        return CompanyBundle(
            profile=profile,
            filings=filings,
            facts=facts,
            snapshots=(ticker_snapshot, submissions_snapshot, facts_snapshot),
        )

    def get_json(
        self,
        url: str,
        *,
        cache_key: str,
        max_age: timedelta,
        refresh: bool = False,
        offline: bool = False,
    ) -> SecSnapshot:
        safe_key = re.sub(r"[^a-zA-Z0-9_.-]", "-", cache_key)
        cache_dir = self.cache_root / safe_key
        metadata_path = cache_dir / "latest.meta.json"
        cached = self._read_cached_snapshot(metadata_path)
        if cached and cached.url != url:
            raise SecDataError(
                f"cached SEC response URL does not match the requested resource: {cache_key}"
            )
        if cached and (offline or (not refresh and self._is_fresh(cached, max_age))):
            return SecSnapshot(**{**cached.__dict__, "cache_hit": True})
        if offline:
            raise SecTransportError(f"no cached SEC response is available for {cache_key}")

        self._validate_user_agent()
        self._throttle()
        headers = {"User-Agent": self.user_agent or "", "Accept": "application/json"}
        try:
            raw = self.transport(url, headers, self.timeout)
        except (OSError, urllib.error.URLError, urllib.error.HTTPError) as exc:
            raise SecTransportError(f"SEC request failed for {url}: {exc}") from exc
        self._last_request_at = time.monotonic()

        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SecDataError(f"SEC returned invalid JSON for {url}") from exc
        if not isinstance(payload, dict):
            raise SecDataError(f"SEC returned a non-object JSON response for {url}")

        observed_at = datetime.now(UTC).isoformat()
        digest = hashlib.sha256(raw).hexdigest()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        cache_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = cache_dir / f"{stamp}-{digest[:12]}.json"
        self._atomic_write(snapshot_path, raw)
        metadata = {
            "url": url,
            "observed_at": observed_at,
            "sha256": digest,
            "snapshot_file": snapshot_path.name,
        }
        self._atomic_write(metadata_path, json.dumps(metadata, indent=2, sort_keys=True).encode())
        return SecSnapshot(payload, url, observed_at, digest, snapshot_path, False)

    def get_document(
        self,
        url: str,
        *,
        cache_key: str,
        max_age: timedelta = timedelta(days=30),
        refresh: bool = False,
        offline: bool = False,
    ) -> SecDocumentSnapshot:
        safe_key = re.sub(r"[^a-zA-Z0-9_.-]", "-", cache_key)
        cache_dir = self.cache_root / "documents" / safe_key
        metadata_path = cache_dir / "latest.meta.json"
        cached = self._read_cached_document(metadata_path)
        if cached and cached.url != url:
            raise SecDataError(
                f"cached SEC document URL does not match the requested resource: {cache_key}"
            )
        if cached and (offline or (not refresh and self._is_fresh_document(cached, max_age))):
            return SecDocumentSnapshot(**{**cached.__dict__, "cache_hit": True})
        if offline:
            raise SecTransportError(f"no cached SEC document is available for {cache_key}")

        self._validate_user_agent()
        self._throttle()
        headers = {
            "User-Agent": self.user_agent or "",
            "Accept": "text/html,application/xhtml+xml,text/plain",
        }
        try:
            raw = self.transport(url, headers, self.timeout)
        except (OSError, urllib.error.URLError, urllib.error.HTTPError) as exc:
            raise SecTransportError(f"SEC document request failed for {url}: {exc}") from exc
        self._last_request_at = time.monotonic()
        if not raw or len(raw) > 50 * 1024 * 1024:
            raise SecDataError(f"SEC returned an empty or oversized document for {url}")
        prefix = raw[:4096].lower()
        if b"<html" not in prefix and b"<xbrl" not in prefix and b"<?xml" not in prefix:
            raise SecDataError(f"SEC returned an unsupported document format for {url}")

        observed_at = datetime.now(UTC).isoformat()
        digest = hashlib.sha256(raw).hexdigest()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        cache_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = cache_dir / f"{stamp}-{digest[:12]}.html"
        self._atomic_write(snapshot_path, raw)
        metadata = {
            "url": url,
            "observed_at": observed_at,
            "sha256": digest,
            "snapshot_file": snapshot_path.name,
        }
        self._atomic_write(metadata_path, json.dumps(metadata, indent=2, sort_keys=True).encode())
        return SecDocumentSnapshot(url, observed_at, digest, snapshot_path, False)

    def _read_cached_snapshot(self, metadata_path: Path) -> SecSnapshot | None:
        if not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text("utf-8"))
            cache_dir = metadata_path.parent.resolve()
            snapshot_path = (cache_dir / metadata["snapshot_file"]).resolve()
            if snapshot_path.parent != cache_dir or snapshot_path.suffix != ".json":
                raise SecDataError(f"unsafe SEC cache snapshot path: {snapshot_path}")
            raw = snapshot_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != metadata["sha256"]:
                raise SecDataError(f"cached SEC response failed hash verification: {snapshot_path}")
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise SecDataError(f"cached SEC response is not a JSON object: {snapshot_path}")
            return SecSnapshot(
                payload=payload,
                url=str(metadata["url"]),
                observed_at=str(metadata["observed_at"]),
                sha256=digest,
                path=snapshot_path,
                cache_hit=True,
            )
        except (KeyError, OSError, json.JSONDecodeError) as exc:
            raise SecDataError(f"invalid SEC cache metadata: {metadata_path}") from exc

    def _read_cached_document(self, metadata_path: Path) -> SecDocumentSnapshot | None:
        if not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text("utf-8"))
            cache_dir = metadata_path.parent.resolve()
            snapshot_path = (cache_dir / metadata["snapshot_file"]).resolve()
            if snapshot_path.parent != cache_dir or snapshot_path.suffix != ".html":
                raise SecDataError(f"unsafe SEC document cache path: {snapshot_path}")
            raw = snapshot_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != metadata["sha256"]:
                raise SecDataError(f"cached SEC document failed hash verification: {snapshot_path}")
            return SecDocumentSnapshot(
                url=str(metadata["url"]),
                observed_at=str(metadata["observed_at"]),
                sha256=digest,
                path=snapshot_path,
                cache_hit=True,
            )
        except (KeyError, OSError, json.JSONDecodeError) as exc:
            raise SecDataError(f"invalid SEC document cache metadata: {metadata_path}") from exc

    @staticmethod
    def _is_fresh(snapshot: SecSnapshot, max_age: timedelta) -> bool:
        try:
            observed_at = datetime.fromisoformat(snapshot.observed_at)
        except ValueError as exc:
            raise SecDataError(
                f"cached SEC response has an invalid observed_at timestamp: {snapshot.path}"
            ) from exc
        if observed_at.tzinfo is None:
            raise SecDataError(
                f"cached SEC response has a timezone-naive observed_at timestamp: {snapshot.path}"
            )
        return datetime.now(UTC) - observed_at <= max_age

    @staticmethod
    def _is_fresh_document(snapshot: SecDocumentSnapshot, max_age: timedelta) -> bool:
        try:
            observed_at = datetime.fromisoformat(snapshot.observed_at)
        except ValueError as exc:
            raise SecDataError(
                f"cached SEC document has an invalid observed_at timestamp: {snapshot.path}"
            ) from exc
        if observed_at.tzinfo is None:
            raise SecDataError(
                f"cached SEC document has a timezone-naive observed_at timestamp: {snapshot.path}"
            )
        return datetime.now(UTC) - observed_at <= max_age

    def _validate_user_agent(self) -> None:
        if not self.user_agent or "@" not in self.user_agent or len(self.user_agent) < 10:
            raise SecConfigurationError(
                "SEC_USER_AGENT must identify the application and a contact email, for example "
                "'Atlas Research name@example.com'"
            )

    def _throttle(self) -> None:
        if self._last_request_at is None:
            return
        remaining = self.minimum_interval_seconds - (time.monotonic() - self._last_request_at)
        if remaining > 0:
            time.sleep(remaining)

    @staticmethod
    def _urlopen_transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()

    @staticmethod
    def _atomic_write(path: Path, content: bytes) -> None:
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_bytes(content)
        temporary.replace(path)


def resolve_ticker(payload: JsonObject, ticker: str) -> CompanyIdentity:
    fields = payload.get("fields")
    data = payload.get("data")
    if not isinstance(fields, list) or not isinstance(data, list):
        raise SecDataError("SEC ticker index is missing fields or data")

    for raw_row in data:
        if not isinstance(raw_row, list) or len(raw_row) != len(fields):
            continue
        row = dict(zip(fields, raw_row, strict=True))
        if str(row.get("ticker", "")).upper() != ticker.upper():
            continue
        try:
            return CompanyIdentity(
                cik=int(row["cik"]),
                name=str(row["name"]),
                ticker=str(row["ticker"]).upper(),
                exchange=str(row.get("exchange") or ""),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise SecDataError(f"invalid ticker record for {ticker}") from exc
    raise TickerNotFoundError(f"ticker {ticker.upper()} was not found in the SEC index")


def parse_submissions(
    snapshot: SecSnapshot, identity: CompanyIdentity
) -> tuple[CompanyProfile, tuple[RecentFiling, ...]]:
    payload = snapshot.payload
    _require_matching_cik(payload, identity, resource="submissions")
    profile = CompanyProfile(
        cik=identity.cik,
        name=str(payload.get("name") or identity.name),
        ticker=identity.ticker,
        exchange=identity.exchange,
        entity_type=str(payload.get("entityType") or ""),
        sic=str(payload.get("sic") or ""),
        sic_description=str(payload.get("sicDescription") or ""),
        fiscal_year_end=str(payload.get("fiscalYearEnd") or ""),
        state_of_incorporation=str(payload.get("stateOfIncorporation") or ""),
        category=str(payload.get("category") or ""),
        source_url=snapshot.url,
        source_hash=snapshot.sha256,
        observed_at=snapshot.observed_at,
    )

    filings_root = payload.get("filings")
    recent = filings_root.get("recent") if isinstance(filings_root, dict) else None
    if not isinstance(recent, dict):
        return profile, ()
    accessions = recent.get("accessionNumber")
    if not isinstance(accessions, list):
        return profile, ()

    filings: list[RecentFiling] = []
    for index, accession_value in enumerate(accessions):
        accession = str(accession_value or "")
        filing_date = _column_value(recent, "filingDate", index)
        form = _column_value(recent, "form", index)
        if not accession or not filing_date or not form:
            continue
        primary_document = _column_value(recent, "primaryDocument", index)
        compact_accession = accession.replace("-", "")
        document_url = (
            ARCHIVES_URL.format(
                cik=identity.cik,
                accession=compact_accession,
                document=primary_document,
            )
            if primary_document
            else None
        )
        filings.append(
            RecentFiling(
                cik=identity.cik,
                accession_number=accession,
                filing_date=filing_date,
                report_date=_column_value(recent, "reportDate", index),
                acceptance_datetime=_column_value(recent, "acceptanceDateTime", index),
                form=form,
                primary_document=primary_document,
                description=_column_value(recent, "primaryDocDescription", index),
                document_url=document_url,
                source_url=snapshot.url,
                source_hash=snapshot.sha256,
                observed_at=snapshot.observed_at,
            )
        )
    return profile, tuple(sorted(filings, key=lambda item: item.filing_date, reverse=True))


def parse_company_facts(
    snapshot: SecSnapshot, identity: CompanyIdentity
) -> tuple[FundamentalFact, ...]:
    _require_matching_cik(snapshot.payload, identity, resource="company facts")
    facts_root = snapshot.payload.get("facts")
    if not isinstance(facts_root, dict):
        raise SecDataError("SEC company facts response is missing facts")

    facts: list[FundamentalFact] = []
    for spec in METRIC_SPECS:
        taxonomy = facts_root.get(spec.taxonomy)
        if not isinstance(taxonomy, dict):
            continue
        covered_contexts: dict[tuple[object, ...], tuple[str, float]] = {}
        for selected_tag in spec.tags:
            tag_payload = taxonomy.get(selected_tag)
            if not isinstance(tag_payload, dict):
                continue
            units_root = tag_payload.get("units")
            if not isinstance(units_root, dict):
                continue
            selected_unit = next(
                (unit for unit in spec.units if isinstance(units_root.get(unit), list)), None
            )
            if not selected_unit:
                continue
            for raw_fact in units_root[selected_unit]:
                if not isinstance(raw_fact, dict) or raw_fact.get("form") not in ALLOWED_FACT_FORMS:
                    continue
                accession = str(raw_fact.get("accn") or "")
                end_date = _valid_iso_date(raw_fact.get("end"))
                filed_date = _valid_iso_date(raw_fact.get("filed"))
                value = raw_fact.get("val")
                if not accession or not end_date or not filed_date or isinstance(value, bool):
                    continue
                try:
                    numeric_value = float(value)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(numeric_value):
                    continue
                start_date = _valid_iso_date(raw_fact.get("start"))
                fiscal_year = _optional_int(raw_fact.get("fy"))
                form = str(raw_fact["form"])
                context = (
                    selected_unit,
                    start_date,
                    end_date,
                    filed_date,
                    accession,
                    form,
                )
                existing = covered_contexts.get(context)
                if existing:
                    existing_tag, existing_value = existing
                    if existing_tag == selected_tag and existing_value != numeric_value:
                        raise SecDataError(
                            "SEC company facts contains conflicting values for the same "
                            "XBRL context"
                        )
                    continue
                covered_contexts[context] = (selected_tag, numeric_value)
                fact_id = _build_fact_id(
                    identity.cik,
                    spec.metric,
                    selected_tag,
                    selected_unit,
                    start_date,
                    end_date,
                    filed_date,
                    accession,
                    form,
                )
                facts.append(
                    FundamentalFact(
                        fact_id=fact_id,
                        cik=identity.cik,
                        ticker=identity.ticker,
                        metric=spec.metric,
                        label=spec.label,
                        taxonomy=spec.taxonomy,
                        tag=selected_tag,
                        unit=selected_unit,
                        start_date=start_date,
                        end_date=end_date,
                        filed_date=filed_date,
                        accession_number=accession,
                        form=form,
                        fiscal_year=fiscal_year,
                        fiscal_period=(str(raw_fact.get("fp")) if raw_fact.get("fp") else None),
                        frame=(str(raw_fact.get("frame")) if raw_fact.get("frame") else None),
                        value=numeric_value,
                        source_url=snapshot.url,
                        source_hash=snapshot.sha256,
                        observed_at=snapshot.observed_at,
                    )
                )
    return tuple(
        sorted(
            facts,
            key=lambda item: (item.metric, item.filed_date, item.end_date, item.accession_number),
        )
    )


def latest_facts_by_metric(
    facts: tuple[FundamentalFact, ...],
) -> dict[str, FundamentalFact]:
    latest: dict[str, FundamentalFact] = {}
    for fact in facts:
        current = latest.get(fact.metric)
        if current is None or (
            fact.end_date,
            fact.filed_date,
            fact.accession_number,
        ) > (
            current.end_date,
            current.filed_date,
            current.accession_number,
        ):
            latest[fact.metric] = fact
    return latest


def _build_fact_id(
    cik: int,
    metric: str,
    tag: str,
    unit: str,
    start_date: str | None,
    end_date: str,
    filed_date: str,
    accession: str,
    form: str,
) -> str:
    identity = "|".join(
        (
            str(cik),
            metric,
            tag,
            unit,
            start_date or "",
            end_date,
            filed_date,
            accession,
            form,
        )
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _column_value(columns: JsonObject, key: str, index: int) -> str | None:
    values = columns.get(key)
    if not isinstance(values, list) or index >= len(values):
        return None
    value = values[index]
    return str(value) if value not in (None, "") else None


def _valid_iso_date(value: object) -> str | None:
    if not value:
        return None
    text = str(value)
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None
    return text


def _optional_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _require_matching_cik(payload: JsonObject, identity: CompanyIdentity, *, resource: str) -> None:
    try:
        payload_cik = int(payload["cik"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SecDataError(f"SEC {resource} response is missing a valid CIK") from exc
    if payload_cik != identity.cik:
        raise SecDataError(
            f"SEC {resource} response CIK {payload_cik} does not match requested CIK {identity.cik}"
        )
