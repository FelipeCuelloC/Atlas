from __future__ import annotations

import csv
import json
import sys
from datetime import date
from pathlib import Path

import duckdb
import pytest

from atlas_finance.cli import main
from atlas_finance.company import build_company_dossier
from atlas_finance.connectors.sec import (
    COMPANY_FACTS_URL,
    SUBMISSIONS_URL,
    TICKER_INDEX_URL,
    SecClient,
)
from atlas_finance.financials import (
    FinancialNormalizationError,
    build_financial_normalization,
)

FIXTURES = Path(__file__).parent / "fixtures" / "sec"


def _load_company(runtime_root: Path) -> None:
    responses = {
        TICKER_INDEX_URL: (FIXTURES / "tickers.json").read_bytes(),
        SUBMISSIONS_URL.format(cik=1234567): (FIXTURES / "submissions.json").read_bytes(),
        COMPANY_FACTS_URL.format(cik=1234567): (FIXTURES / "companyfacts.json").read_bytes(),
    }
    client = SecClient(
        runtime_root,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda url, _headers, _timeout: responses[url],
        minimum_interval_seconds=0,
    )
    build_company_dossier(runtime_root, ticker="ATLS", client=client)


def test_financial_normalization_writes_auditable_artifacts_and_warehouse(
    tmp_path: Path,
) -> None:
    _load_company(tmp_path)

    outcome = build_financial_normalization(
        tmp_path,
        ticker="atls",
        as_of=date(2025, 12, 31),
    )

    expected = {
        "Source_Index.csv",
        "Normalized_Financials_Long.csv",
        "Financial_Ratios.csv",
        "Conflict_Log.csv",
        "QA_Flags.csv",
        "Validation_Checks.csv",
        "summary.json",
        "manifest.json",
    }
    assert {path.name for path in outcome.artifact_dir.iterdir()} == expected
    manifest = json.loads((outcome.artifact_dir / "manifest.json").read_text("utf-8"))
    assert manifest["as_of"] == "2025-12-31"
    assert manifest["source_ids"]
    assert all(manifest["source_hashes"])
    assert outcome.summary["normalized_rows"] > 0
    assert outcome.summary["ratio_rows"] > 0
    assert outcome.summary["failed_checks"] == 0

    with (outcome.artifact_dir / "Conflict_Log.csv").open(encoding="utf-8", newline="") as handle:
        assert "conflict_id" in next(csv.reader(handle))
    with duckdb.connect(str(outcome.warehouse_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM normalized_financials").fetchone()[0] > 0
        assert connection.execute("SELECT count(*) FROM financial_ratios").fetchone()[0] > 0
        assert (
            connection.execute("SELECT count(*) FROM financial_normalization_runs").fetchone()[0]
            == 1
        )
        assert (
            connection.execute(
                "SELECT count(*) FROM normalized_financials WHERE evidence_label IS NULL"
            ).fetchone()[0]
            == 0
        )


def test_financial_normalization_enforces_as_of_cutoff(tmp_path: Path) -> None:
    _load_company(tmp_path)

    with pytest.raises(FinancialNormalizationError, match="No supported financial facts"):
        build_financial_normalization(
            tmp_path,
            ticker="ATLS",
            as_of=date(2025, 1, 1),
        )


def test_financials_command_and_status_use_stored_company(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _load_company(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "atlas",
            "--runtime",
            str(tmp_path),
            "financials",
            "ATLS",
            "--as-of",
            "2025-12-31",
        ],
    )

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "success"
    assert output["ticker"] == "ATLS"

    monkeypatch.setattr(sys, "argv", ["atlas", "--runtime", str(tmp_path), "status"])
    with pytest.raises(SystemExit) as status_exit:
        main()

    assert status_exit.value.code == 0
    status = json.loads(capsys.readouterr().out)
    assert status["financial_normalizations"][0]["ticker"] == "ATLS"
    assert status["financial_normalizations"][0]["as_of"] == "2025-12-31"


def test_financials_command_explains_missing_dossier(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["atlas", "--runtime", str(tmp_path), "financials", "MISSING"],
    )

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 2
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "error"
    assert "atlas company TICKER" in output["error"]
