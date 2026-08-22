from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from atlas_finance import __version__
from atlas_finance.company_quality import validate_company_bundle
from atlas_finance.company_report import write_company_report
from atlas_finance.connectors.sec import SecClient, SecDataError, latest_facts_by_metric
from atlas_finance.storage import Warehouse


@dataclass(frozen=True)
class CompanyDossierOutcome:
    run_id: str
    ticker: str
    report_path: Path
    warehouse_path: Path
    summary: dict[str, object]


def build_company_dossier(
    runtime_root: Path,
    *,
    ticker: str,
    client: SecClient,
    refresh: bool = False,
    offline: bool = False,
) -> CompanyDossierOutcome:
    runtime_root = runtime_root.resolve()
    started = datetime.now(UTC)
    bundle = client.fetch_company_bundle(ticker, refresh=refresh, offline=offline)
    quality = validate_company_bundle(bundle)
    if not quality.is_valid:
        raise SecDataError("company data quality gate failed: " + "; ".join(quality.errors))
    normalized_ticker = bundle.profile.ticker
    run_id = f"sec-{normalized_ticker}-{started.strftime('%Y%m%dT%H%M%S%fZ')}"

    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    warehouse.write_company_bundle(bundle)

    latest = latest_facts_by_metric(bundle.facts)
    summary: dict[str, object] = {
        "run_id": run_id,
        "ticker": normalized_ticker,
        "cik": bundle.profile.cik,
        "company_name": bundle.profile.name,
        "facts_stored": len(bundle.facts),
        "metrics_available": sorted(latest),
        "filings_stored": len(bundle.filings),
        "observed_at": started.isoformat(),
        "source": "SEC EDGAR",
        "quality": quality.to_dict(),
    }
    output_dir = runtime_root / "artifacts" / "companies" / normalized_ticker / run_id
    report_path = write_company_report(
        output_dir,
        run_id=run_id,
        bundle=bundle,
        summary=summary,
    )
    manifest = {
        "atlas_version": __version__,
        "run_id": run_id,
        "generated_at": started.isoformat(),
        "ticker": normalized_ticker,
        "cik": bundle.profile.cik,
        "sources": [
            {
                "url": snapshot.url,
                "observed_at": snapshot.observed_at,
                "sha256": snapshot.sha256,
                "cache_hit": snapshot.cache_hit,
                "local_snapshot": str(snapshot.path.relative_to(runtime_root)),
            }
            for snapshot in bundle.snapshots
        ],
        "quality": quality.to_dict(),
        "artifacts": ["company.json", "facts.csv", "filings.csv", "summary.json", "report.html"],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    warehouse.record_company_dossier(
        run_id=run_id,
        ticker=normalized_ticker,
        cik=bundle.profile.cik,
        generated_at=started.isoformat(),
        summary=summary,
        artifact_dir=str(output_dir.relative_to(runtime_root)),
        source_hashes=[snapshot.sha256 for snapshot in bundle.snapshots],
    )
    return CompanyDossierOutcome(
        run_id=run_id,
        ticker=normalized_ticker,
        report_path=report_path,
        warehouse_path=warehouse_path,
        summary=summary,
    )
