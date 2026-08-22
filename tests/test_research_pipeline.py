from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import duckdb
import polars as pl
import pytest

from atlas_finance.cli import main
from atlas_finance.company import build_company_dossier
from atlas_finance.company_research import _market_is_research_grade, build_research
from atlas_finance.connectors.alpha_vantage import AlphaVantageClient
from atlas_finance.connectors.sec import (
    COMPANY_FACTS_URL,
    SUBMISSIONS_URL,
    TICKER_INDEX_URL,
    SecClient,
)
from atlas_finance.market import build_market_history

SEC_FIXTURES = Path(__file__).parent / "fixtures" / "sec"
MARKET_FIXTURE = Path(__file__).parent / "fixtures" / "market" / "alpha_vantage_daily.csv"


def _prepare_sources(runtime_root: Path) -> dict[str, bytes]:
    responses = {
        TICKER_INDEX_URL: (SEC_FIXTURES / "tickers.json").read_bytes(),
        SUBMISSIONS_URL.format(cik=1234567): (SEC_FIXTURES / "submissions.json").read_bytes(),
        COMPANY_FACTS_URL.format(cik=1234567): (SEC_FIXTURES / "companyfacts.json").read_bytes(),
    }
    company_client = SecClient(
        runtime_root,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda url, _headers, _timeout: responses[url],
        minimum_interval_seconds=0,
    )
    build_company_dossier(runtime_root, ticker="ATLS", client=company_client)
    market_client = AlphaVantageClient(
        runtime_root,
        api_key="test-key",
        transport=lambda *_: MARKET_FIXTURE.read_bytes(),
    )
    build_market_history(runtime_root, symbol="ATLS", client=market_client)

    with duckdb.connect(str(runtime_root / "data" / "atlas.duckdb"), read_only=True) as connection:
        urls = [
            row[0]
            for row in connection.execute(
                "SELECT document_url FROM sec_filings WHERE document_url IS NOT NULL"
            ).fetchall()
        ]
    return {url: _filing_html(url) for url in urls}


def _filing_html(url: str) -> bytes:
    words = " ".join(f"evidence{index}" for index in range(360))
    return (
        "<html><body><h1>Item 1. Business</h1>"
        f"<p>Official filing at {url}. {words}</p>"
        "<h2>Item 1A. Risk Factors</h2>"
        "<p>Demand, execution and competition may affect future results.</p>"
        "</body></html>"
    ).encode()


def test_research_combines_financial_market_and_document_evidence(tmp_path: Path) -> None:
    document_responses = _prepare_sources(tmp_path)
    client = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda url, _headers, _timeout: document_responses[url],
        minimum_interval_seconds=0,
    )

    outcome = build_research(
        tmp_path,
        ticker="ATLS",
        as_of=date(2025, 12, 31),
        client=client,
    )

    assert outcome.report_path.exists()
    assert outcome.summary["readiness"] == "partial"
    assert outcome.summary["market_rows"] == 5
    assert outcome.summary["documents"] == 3
    assert outcome.summary["evidence_fragments"] > 0
    assert outcome.summary["valuation_status"] == "unavailable"
    assert outcome.summary["valuation_scenarios"] == 0
    assert outcome.summary["monitoring_baseline"] == "established"
    assert isinstance(outcome.summary["monitoring_snapshot"], dict)
    assert outcome.summary["recommendation"] is None
    thesis = json.loads((outcome.artifact_dir / "thesis.json").read_text("utf-8"))
    assert thesis["status"] == "draft_needs_human_review"
    assert thesis["thesis_statement"] == ""
    assert thesis["candidate_fragment_ids"]
    assert thesis["hypotheses"] == []
    assert thesis["hypothesis_outcomes"]["met"] == 0
    manifest = json.loads((outcome.artifact_dir / "manifest.json").read_text("utf-8"))
    assert len(manifest["source_hashes"]) >= 3
    assert (outcome.artifact_dir / "evidence.csv").exists()
    assert (outcome.artifact_dir / "financial_ratios.csv").exists()
    assert (outcome.artifact_dir / "market_prices.csv").exists()
    assert (outcome.artifact_dir / "valuation.json").exists()
    assert (outcome.artifact_dir / "valuation_scenarios.csv").exists()
    assert (outcome.artifact_dir / "alerts.json").exists()
    with duckdb.connect(str(outcome.warehouse_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM company_research").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM filing_documents").fetchone()[0] == 3
        assert connection.execute("SELECT count(*) FROM document_fragments").fetchone()[0] > 0
        assert connection.execute("SELECT count(*) FROM financial_ratios").fetchone()[0] > 0
        assert connection.execute("SELECT count(*) FROM thesis_versions").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM scenario_valuations").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM research_alerts").fetchone()[0] == 0


def test_research_command_reuses_document_cache_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    document_responses = _prepare_sources(tmp_path)
    online = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda url, _headers, _timeout: document_responses[url],
        minimum_interval_seconds=0,
    )
    build_research(
        tmp_path,
        ticker="ATLS",
        as_of=date(2025, 12, 31),
        client=online,
    )
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "atlas",
            "--runtime",
            str(tmp_path),
            "research",
            "ATLS",
            "--as-of",
            "2025-12-31",
            "--offline",
        ],
    )

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "success"
    assert output["summary"]["readiness"] == "partial"
    assert Path(output["report"]).exists()
    thesis = json.loads((Path(output["artifacts"]) / "thesis.json").read_text("utf-8"))
    assert thesis["version"] == 2
    assert output["summary"]["monitoring_baseline"] == "compared"
    assert output["summary"]["alerts"] == 0


def test_research_grade_market_requires_ten_years_and_explicit_actions() -> None:
    dates = pl.date_range(date(2015, 1, 1), date(2025, 1, 2), interval="1d", eager=True)
    complete = pl.DataFrame(
        {
            "date": dates,
            "adjusted_close": [100.0] * len(dates),
            "dividend_amount": [0.0] * len(dates),
            "split_coefficient": [1.0] * len(dates),
        }
    )
    raw = complete.with_columns(
        pl.lit(None, dtype=pl.Float64).alias("adjusted_close"),
        pl.lit(None, dtype=pl.Float64).alias("dividend_amount"),
        pl.lit(None, dtype=pl.Float64).alias("split_coefficient"),
    )

    assert _market_is_research_grade(complete)
    assert not _market_is_research_grade(complete.head(100))
    assert not _market_is_research_grade(raw)
