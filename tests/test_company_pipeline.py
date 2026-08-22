from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import duckdb

from atlas_finance.company import build_company_dossier
from atlas_finance.connectors.sec import (
    COMPANY_FACTS_URL,
    SUBMISSIONS_URL,
    TICKER_INDEX_URL,
    SecClient,
)
from atlas_finance.storage import Warehouse

FIXTURES = Path(__file__).parent / "fixtures" / "sec"


def _fixture_client(runtime_root: Path) -> SecClient:
    responses = {
        TICKER_INDEX_URL: (FIXTURES / "tickers.json").read_bytes(),
        SUBMISSIONS_URL.format(cik=1234567): (FIXTURES / "submissions.json").read_bytes(),
        COMPANY_FACTS_URL.format(cik=1234567): (FIXTURES / "companyfacts.json").read_bytes(),
    }

    def transport(url: str, _headers: dict[str, str], _timeout: float) -> bytes:
        return responses[url]

    return SecClient(
        runtime_root,
        user_agent="Atlas Tests tests@example.com",
        transport=transport,
        minimum_interval_seconds=0,
    )


def test_company_dossier_runs_offline_with_deterministic_transport(tmp_path: Path) -> None:
    client = _fixture_client(tmp_path)
    outcome = build_company_dossier(tmp_path, ticker="ATLS", client=client)

    assert outcome.report_path.exists()
    assert "ATLAS DEMO CORP" in outcome.report_path.read_text("utf-8")
    manifest = json.loads((outcome.report_path.parent / "manifest.json").read_text("utf-8"))
    assert len(manifest["sources"]) == 3
    assert all(source["sha256"] for source in manifest["sources"])
    assert manifest["quality"]["is_valid"] is True
    assert manifest["quality"]["broken_source_links"] == 0
    assert outcome.summary["facts_stored"] == 13

    with duckdb.connect(str(outcome.warehouse_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM companies").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM sec_filings").fetchone()[0] == 3
        assert connection.execute("SELECT count(*) FROM company_facts").fetchone()[0] == 13
        assert connection.execute("SELECT count(*) FROM company_dossiers").fetchone()[0] == 1
        orphaned_facts = connection.execute(
            """
            SELECT count(*)
            FROM company_facts AS fact
            LEFT JOIN companies AS company USING (cik)
            WHERE company.cik IS NULL OR fact.ticker <> company.ticker
            """
        ).fetchone()[0]
        assert orphaned_facts == 0


def test_company_storage_infers_sparse_optional_columns_across_full_batch(
    tmp_path: Path,
) -> None:
    bundle = _fixture_client(tmp_path).fetch_company_bundle("ATLS")
    filing_seed = bundle.filings[0]
    fact_seed = bundle.facts[0]
    filings = tuple(
        replace(
            filing_seed,
            accession_number=f"0001234567-25-{index:06d}",
            report_date=None if index < 100 else "2025-03-31",
        )
        for index in range(101)
    )
    facts = tuple(
        replace(
            fact_seed,
            fact_id=f"{index:064x}",
            accession_number=f"0001234567-25-{index:06d}",
            start_date=None if index < 100 else "2025-01-01",
        )
        for index in range(101)
    )
    warehouse = Warehouse(tmp_path / "data" / "atlas.duckdb")
    warehouse.initialize()

    warehouse.write_company_bundle(replace(bundle, filings=filings, facts=facts))

    with warehouse.connect() as connection:
        assert connection.execute("SELECT count(*) FROM sec_filings").fetchone()[0] == 101
        assert connection.execute("SELECT count(*) FROM company_facts").fetchone()[0] == 101
