from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, fields
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance import __version__
from atlas_finance.financial_normalizer import (
    FinancialNormalizationPackage,
    FinancialQAFlag,
    FinancialRatio,
    FinancialValidationCheck,
    NormalizationConflict,
    NormalizedFinancial,
    SourceIndexEntry,
    normalize_financials,
)
from atlas_finance.storage import Warehouse


class FinancialNormalizationError(RuntimeError):
    """Raised when a financial normalization run cannot be completed safely."""


@dataclass(frozen=True)
class FinancialNormalizationOutcome:
    run_id: str
    ticker: str
    artifact_dir: Path
    warehouse_path: Path
    summary: dict[str, object]


def build_financial_normalization(
    runtime_root: Path,
    *,
    ticker: str,
    as_of: date,
) -> FinancialNormalizationOutcome:
    runtime_root = runtime_root.resolve()
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    if not warehouse_path.exists():
        raise FinancialNormalizationError(
            "Atlas has no local warehouse; run 'atlas company TICKER' first."
        )

    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    normalized_ticker = ticker.strip().upper()
    profile = warehouse.load_company(normalized_ticker)
    if profile is None:
        raise FinancialNormalizationError(
            f"No SEC dossier is stored for {normalized_ticker}; "
            f"run 'atlas company {normalized_ticker}' first."
        )
    facts = warehouse.load_company_facts(normalized_ticker)
    if not facts:
        raise FinancialNormalizationError(
            f"The stored SEC dossier for {normalized_ticker} contains no financial facts."
        )

    started = datetime.now(UTC)
    package = normalize_financials(
        entity=profile.name,
        ticker=profile.ticker,
        cik=profile.cik,
        facts=facts,
        as_of=as_of,
    )
    if not package.rows:
        raise FinancialNormalizationError(
            f"No supported financial facts for {normalized_ticker} were available "
            f"as of {as_of.isoformat()}."
        )

    run_id = f"financials-{profile.ticker}-{started.strftime('%Y%m%dT%H%M%S%fZ')}"
    output_dir = runtime_root / "artifacts" / "financials" / profile.ticker / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    _write_artifacts(output_dir, package)

    summary: dict[str, object] = {
        "run_id": run_id,
        "ticker": profile.ticker,
        "cik": profile.cik,
        "company_name": profile.name,
        "as_of": as_of.isoformat(),
        "readiness": package.readiness,
        "normalized_rows": len(package.rows),
        "ratio_rows": len(package.ratios),
        "ratios": sorted({ratio.ratio_id for ratio in package.ratios}),
        "annual_rows": sum(row.period_type == "annual" for row in package.rows),
        "quarterly_rows": sum(row.period_type == "quarterly" for row in package.rows),
        "metrics": sorted({row.line_item_id for row in package.rows}),
        "sources": len(package.sources),
        "conflicts": len(package.conflicts),
        "open_flags": len(package.flags),
        "blockers": sum(flag.severity == "blocker" for flag in package.flags),
        "failed_checks": sum(check.result == "fail" for check in package.checks),
        "generated_at": started.isoformat(),
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )
    manifest = {
        "atlas_version": __version__,
        "run_id": run_id,
        "generated_at": started.isoformat(),
        "ticker": profile.ticker,
        "cik": profile.cik,
        "as_of": as_of.isoformat(),
        "readiness": package.readiness,
        "source_ids": [source.source_id for source in package.sources],
        "source_locations": [source.location for source in package.sources],
        "source_hashes": sorted({row.source_hash for row in package.rows}),
        "artifacts": [
            "Source_Index.csv",
            "Normalized_Financials_Long.csv",
            "Financial_Ratios.csv",
            "Conflict_Log.csv",
            "QA_Flags.csv",
            "Validation_Checks.csv",
            "summary.json",
        ],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    warehouse.write_financial_normalization(
        run_id=run_id,
        generated_at=started.isoformat(),
        package=package,
        summary=summary,
        artifact_dir=str(output_dir.relative_to(runtime_root)),
    )
    return FinancialNormalizationOutcome(
        run_id=run_id,
        ticker=profile.ticker,
        artifact_dir=output_dir,
        warehouse_path=warehouse_path,
        summary=summary,
    )


def _write_artifacts(output_dir: Path, package: FinancialNormalizationPackage) -> None:
    _write_dataclass_csv(output_dir / "Source_Index.csv", SourceIndexEntry, package.sources)
    _write_dataclass_csv(
        output_dir / "Normalized_Financials_Long.csv",
        NormalizedFinancial,
        package.rows,
    )
    _write_dataclass_csv(
        output_dir / "Financial_Ratios.csv",
        FinancialRatio,
        package.ratios,
    )
    _write_dataclass_csv(
        output_dir / "Conflict_Log.csv",
        NormalizationConflict,
        package.conflicts,
    )
    _write_dataclass_csv(
        output_dir / "QA_Flags.csv",
        FinancialQAFlag,
        package.flags,
    )
    _write_dataclass_csv(
        output_dir / "Validation_Checks.csv",
        FinancialValidationCheck,
        package.checks,
    )


def _write_dataclass_csv[RowType](
    path: Path,
    row_type: type[RowType],
    rows: tuple[RowType, ...],
) -> None:
    field_names = [field.name for field in fields(row_type)]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=field_names)
        writer.writeheader()
        writer.writerows(asdict(row) for row in rows)
