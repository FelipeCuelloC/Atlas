from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta

from atlas_finance.connectors.sec import TICKER_INDEX_URL, CompanyBundle

CORE_METRICS = {"revenue", "net_income", "assets", "liabilities", "equity"}


@dataclass(frozen=True)
class CompanyQualityReport:
    cik: int
    filings: int
    facts: int
    metrics: int
    duplicate_filing_keys: int
    duplicate_fact_keys: int
    invalid_date_rows: int
    broken_source_links: int
    stale_snapshots: int
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def is_valid(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, object]:
        return asdict(self) | {
            "is_valid": self.is_valid,
            "duplicate_filing_rate": self.duplicate_filing_keys / max(self.filings, 1),
            "duplicate_fact_rate": self.duplicate_fact_keys / max(self.facts, 1),
        }


def validate_company_bundle(
    bundle: CompanyBundle, *, now: datetime | None = None
) -> CompanyQualityReport:
    errors: list[str] = []
    warnings: list[str] = []
    profile = bundle.profile
    snapshot_hashes = {snapshot.sha256 for snapshot in bundle.snapshots}

    filing_keys = [filing.accession_number for filing in bundle.filings]
    fact_keys = [fact.fact_id for fact in bundle.facts]
    duplicate_filing_keys = len(filing_keys) - len(set(filing_keys))
    duplicate_fact_keys = len(fact_keys) - len(set(fact_keys))
    invalid_date_rows = 0
    broken_source_links = 0
    stale_snapshots = 0

    if not profile.name or not profile.ticker or profile.cik <= 0:
        errors.append("company profile is missing a valid name, ticker or CIK")
    if len(bundle.snapshots) != 3:
        errors.append(f"expected 3 SEC source snapshots, found {len(bundle.snapshots)}")
    if any(not _is_sha256(source_hash) for source_hash in snapshot_hashes):
        errors.append("one or more SEC snapshots have an invalid SHA-256")
    if profile.source_hash not in snapshot_hashes:
        broken_source_links += 1
    if duplicate_filing_keys:
        errors.append(f"found {duplicate_filing_keys} duplicate filing accession keys")
    if duplicate_fact_keys:
        errors.append(f"found {duplicate_fact_keys} duplicate fundamental fact keys")

    for filing in bundle.filings:
        if filing.cik != profile.cik:
            errors.append(
                f"filing {filing.accession_number} belongs to CIK {filing.cik}, not {profile.cik}"
            )
        if filing.source_hash not in snapshot_hashes:
            broken_source_links += 1
        if not _is_iso_date(filing.filing_date):
            invalid_date_rows += 1
        if filing.report_date and not _is_iso_date(filing.report_date):
            invalid_date_rows += 1

    for fact in bundle.facts:
        if fact.cik != profile.cik or fact.ticker != profile.ticker:
            errors.append(f"fact {fact.fact_id[:12]} does not match the company identity")
        if fact.source_hash not in snapshot_hashes:
            broken_source_links += 1
        start = _date_or_none(fact.start_date)
        end = _date_or_none(fact.end_date)
        filed = _date_or_none(fact.filed_date)
        if end is None or filed is None or (start and start > end) or (end and filed < end):
            invalid_date_rows += 1

    if invalid_date_rows:
        errors.append(f"found {invalid_date_rows} rows with invalid or impossible dates")
    if broken_source_links:
        errors.append(f"found {broken_source_links} rows without a matching source snapshot")
    if not bundle.filings:
        warnings.append("SEC snapshot contains no recent filings")
    if not bundle.facts:
        warnings.append("SEC snapshot contains no supported fundamental facts")

    metrics = {fact.metric for fact in bundle.facts}
    missing_core_metrics = sorted(CORE_METRICS.difference(metrics))
    if missing_core_metrics:
        warnings.append("missing core metrics: " + ", ".join(missing_core_metrics))

    evaluated_at = now or datetime.now(UTC)
    for snapshot in bundle.snapshots:
        try:
            observed_at = datetime.fromisoformat(snapshot.observed_at)
        except ValueError:
            errors.append(f"snapshot {snapshot.sha256[:12]} has an invalid observed_at timestamp")
            continue
        if observed_at.tzinfo is None:
            errors.append(f"snapshot {snapshot.sha256[:12]} has a timezone-naive observed_at")
        elif observed_at > evaluated_at + timedelta(minutes=5):
            errors.append(f"snapshot {snapshot.sha256[:12]} is future-dated")
        else:
            freshness_limit = (
                timedelta(days=8) if snapshot.url == TICKER_INDEX_URL else timedelta(hours=12)
            )
            if evaluated_at - observed_at > freshness_limit:
                stale_snapshots += 1

    if stale_snapshots:
        warnings.append(
            f"{stale_snapshots} SEC source snapshots are older than the freshness target"
        )

    return CompanyQualityReport(
        cik=profile.cik,
        filings=len(bundle.filings),
        facts=len(bundle.facts),
        metrics=len(metrics),
        duplicate_filing_keys=duplicate_filing_keys,
        duplicate_fact_keys=duplicate_fact_keys,
        invalid_date_rows=invalid_date_rows,
        broken_source_links=broken_source_links,
        stale_snapshots=stale_snapshots,
        errors=tuple(dict.fromkeys(errors)),
        warnings=tuple(warnings),
    )


def _date_or_none(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _is_iso_date(value: str) -> bool:
    return _date_or_none(value) is not None


def _is_sha256(value: str) -> bool:
    return len(value) == 64 and all(character in "0123456789abcdef" for character in value.lower())
