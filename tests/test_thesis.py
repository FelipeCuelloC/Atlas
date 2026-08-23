from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from atlas_finance.company import build_company_dossier
from atlas_finance.connectors.sec import (
    COMPANY_FACTS_URL,
    SUBMISSIONS_URL,
    TICKER_INDEX_URL,
    SecClient,
)
from atlas_finance.storage import Warehouse
from atlas_finance.thesis import ThesisError, add_thesis_hypothesis

SEC_FIXTURES = Path(__file__).parent / "fixtures" / "sec"


def _dossier(runtime_root: Path) -> None:
    responses = {
        TICKER_INDEX_URL: (SEC_FIXTURES / "tickers.json").read_bytes(),
        SUBMISSIONS_URL.format(cik=1234567): (SEC_FIXTURES / "submissions.json").read_bytes(),
        COMPANY_FACTS_URL.format(cik=1234567): (SEC_FIXTURES / "companyfacts.json").read_bytes(),
    }
    client = SecClient(
        runtime_root,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda url, _headers, _timeout: responses[url],
        minimum_interval_seconds=0,
    )
    build_company_dossier(runtime_root, ticker="ATLS", client=client)


def test_human_can_add_versioned_measurable_hypothesis(tmp_path: Path) -> None:
    _dossier(tmp_path)

    outcome = add_thesis_hypothesis(
        tmp_path,
        ticker="atls",
        statement="Operating margin remains above 12 percent",
        metric_id="operating_margin",
        operator=">=",
        threshold=12.0,
        deadline=date(2027, 12, 31),
        as_of=date(2026, 8, 21),
        confidence_probability=0.7,
    )

    assert outcome.version == 1
    assert (outcome.artifact_dir / "thesis.json").exists()
    thesis = Warehouse(outcome.warehouse_path).latest_thesis("ATLS")
    assert thesis is not None
    assert thesis["hypotheses"][0]["status"] == "open"
    assert thesis["hypotheses"][0]["confidence_probability"] == 0.7
    assert thesis["hypothesis_outcomes"]["open"] == 1
    assert thesis["recommendation"] is None


def test_hypothesis_rejects_unknown_metric(tmp_path: Path) -> None:
    _dossier(tmp_path)

    with pytest.raises(ThesisError, match="Unsupported"):
        add_thesis_hypothesis(
            tmp_path,
            ticker="ATLS",
            statement="Unknown metric rises",
            metric_id="magic_alpha",
            operator=">",
            threshold=1.0,
            deadline=date(2027, 12, 31),
            as_of=date(2026, 8, 21),
        )


def test_hypothesis_rejects_invalid_confidence(tmp_path: Path) -> None:
    _dossier(tmp_path)

    with pytest.raises(ThesisError, match="Confidence probability"):
        add_thesis_hypothesis(
            tmp_path,
            ticker="ATLS",
            statement="An overconfident hypothesis",
            metric_id="operating_margin",
            operator=">",
            threshold=1.0,
            deadline=date(2027, 12, 31),
            as_of=date(2026, 8, 21),
            confidence_probability=1.0,
        )


def test_historical_thesis_lookup_never_loads_a_future_version(tmp_path: Path) -> None:
    _dossier(tmp_path)
    first = add_thesis_hypothesis(
        tmp_path,
        ticker="ATLS",
        statement="First measurable hypothesis",
        metric_id="operating_margin",
        operator=">=",
        threshold=12.0,
        deadline=date(2027, 12, 31),
        as_of=date(2026, 8, 21),
    )
    second = add_thesis_hypothesis(
        tmp_path,
        ticker="ATLS",
        statement="Second measurable hypothesis",
        metric_id="revenue_growth",
        operator=">=",
        threshold=5.0,
        deadline=date(2028, 12, 31),
        as_of=date(2027, 8, 21),
    )
    warehouse = Warehouse(second.warehouse_path)

    historical = warehouse.latest_thesis("ATLS", as_of="2026-12-31")

    assert historical is not None
    assert historical["version"] == first.version
    assert len(historical["hypotheses"]) == 1
