from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from atlas_finance.connectors.sec import (
    COMPANY_FACTS_URL,
    SUBMISSIONS_URL,
    TICKER_INDEX_URL,
    CompanyIdentity,
    SecClient,
    SecConfigurationError,
    SecDataError,
    SecSnapshot,
    TickerNotFoundError,
    latest_facts_by_metric,
    parse_company_facts,
    parse_submissions,
    resolve_ticker,
)

FIXTURES = Path(__file__).parent / "fixtures" / "sec"


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _snapshot(name: str, url: str) -> SecSnapshot:
    raw = _fixture(name)
    return SecSnapshot(
        payload=json.loads(raw),
        url=url,
        observed_at="2025-05-02T12:00:00+00:00",
        sha256=hashlib.sha256(raw).hexdigest(),
        path=FIXTURES / name,
        cache_hit=False,
    )


def test_parsers_preserve_filing_and_fact_provenance() -> None:
    ticker_payload = json.loads(_fixture("tickers.json"))
    identity = resolve_ticker(ticker_payload, "atls")
    profile, filings = parse_submissions(
        _snapshot("submissions.json", SUBMISSIONS_URL.format(cik=identity.cik)), identity
    )
    facts = parse_company_facts(
        _snapshot("companyfacts.json", COMPANY_FACTS_URL.format(cik=identity.cik)), identity
    )
    latest = latest_facts_by_metric(facts)

    assert identity == CompanyIdentity(1234567, "ATLAS DEMO CORP", "ATLS", "Nasdaq")
    assert profile.sic == "3571"
    assert filings[0].form == "10-Q"
    assert filings[0].document_url and filings[0].document_url.endswith("atls-20250331.htm")
    assert latest["revenue"].value == 300_000_000
    assert latest["revenue"].filed_date == "2025-05-01"
    assert latest["shares_outstanding"].value == 100_000_000
    assert all(fact.form != "8-K" for fact in facts)
    assert all(fact.source_hash for fact in facts)


def test_sec_cache_avoids_repeated_requests(tmp_path: Path) -> None:
    calls: list[str] = []

    def transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        calls.append(url)
        assert "tests@example.com" in headers["User-Agent"]
        assert timeout == 3.0
        return _fixture("tickers.json")

    client = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=transport,
        timeout=3.0,
        minimum_interval_seconds=0,
    )
    first = client.get_json(TICKER_INDEX_URL, cache_key="tickers", max_age=timedelta(days=1))
    second = client.get_json(TICKER_INDEX_URL, cache_key="tickers", max_age=timedelta(days=1))

    assert first.cache_hit is False
    assert second.cache_hit is True
    assert first.sha256 == second.sha256
    assert calls == [TICKER_INDEX_URL]


def test_live_request_requires_declared_contact(tmp_path: Path) -> None:
    client = SecClient(tmp_path, user_agent=None, transport=lambda *_: b"{}")

    with pytest.raises(SecConfigurationError, match="SEC_USER_AGENT"):
        client.get_json(TICKER_INDEX_URL, cache_key="tickers", max_age=timedelta(days=1))


def test_cache_rejects_tampered_snapshot(tmp_path: Path) -> None:
    client = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda *_: _fixture("tickers.json"),
        minimum_interval_seconds=0,
    )
    snapshot = client.get_json(TICKER_INDEX_URL, cache_key="tickers", max_age=timedelta(days=1))
    snapshot.path.write_text("{}", encoding="utf-8")

    with pytest.raises(SecDataError, match="hash verification"):
        client.get_json(TICKER_INDEX_URL, cache_key="tickers", max_age=timedelta(days=1))


def test_ticker_resolution_fails_closed() -> None:
    with pytest.raises(TickerNotFoundError, match="MISSING"):
        resolve_ticker(json.loads(_fixture("tickers.json")), "MISSING")


def test_fact_parser_deduplicates_identical_contexts() -> None:
    payload = deepcopy(json.loads(_fixture("companyfacts.json")))
    revenue = payload["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"][
        "units"
    ]["USD"]
    revenue.append(deepcopy(revenue[-1]))
    raw = json.dumps(payload, sort_keys=True).encode()
    snapshot = SecSnapshot(
        payload=payload,
        url=COMPANY_FACTS_URL.format(cik=1234567),
        observed_at="2025-05-02T12:00:00+00:00",
        sha256=hashlib.sha256(raw).hexdigest(),
        path=FIXTURES / "companyfacts.json",
        cache_hit=False,
    )

    facts = parse_company_facts(snapshot, CompanyIdentity(1234567, "Demo", "ATLS", "Nasdaq"))

    assert len(facts) == 13
    assert len({fact.fact_id for fact in facts}) == 13


def test_fact_parser_accepts_productive_assets_as_capex_fallback() -> None:
    payload = deepcopy(json.loads(_fixture("companyfacts.json")))
    taxonomy = payload["facts"]["us-gaap"]
    primary = taxonomy.pop("PaymentsToAcquirePropertyPlantAndEquipment")
    taxonomy["PaymentsToAcquireProductiveAssets"] = primary
    raw = json.dumps(payload, sort_keys=True).encode()
    snapshot = SecSnapshot(
        payload=payload,
        url=COMPANY_FACTS_URL.format(cik=1234567),
        observed_at="2025-05-02T12:00:00+00:00",
        sha256=hashlib.sha256(raw).hexdigest(),
        path=FIXTURES / "companyfacts.json",
        cache_hit=False,
    )

    facts = parse_company_facts(snapshot, CompanyIdentity(1234567, "Demo", "ATLS", "Nasdaq"))

    capex = [fact for fact in facts if fact.metric == "capital_expenditures"]
    assert capex
    assert all(fact.tag == "PaymentsToAcquireProductiveAssets" for fact in capex)


def test_fact_parser_combines_preferred_and_fallback_tags_without_overlap() -> None:
    payload = deepcopy(json.loads(_fixture("companyfacts.json")))
    taxonomy = payload["facts"]["us-gaap"]
    primary = taxonomy["PaymentsToAcquirePropertyPlantAndEquipment"]
    values = primary["units"]["USD"]
    fallback_value = deepcopy(values[0])
    fallback_value.update(
        {
            "start": "2023-01-01",
            "end": "2023-12-31",
            "filed": "2024-02-15",
            "accn": "0001234567-24-000004",
            "fy": 2023,
        }
    )
    taxonomy["PaymentsToAcquireProductiveAssets"] = {
        **deepcopy(primary),
        "units": {"USD": [fallback_value]},
    }
    raw = json.dumps(payload, sort_keys=True).encode()
    snapshot = SecSnapshot(
        payload=payload,
        url=COMPANY_FACTS_URL.format(cik=1234567),
        observed_at="2025-05-02T12:00:00+00:00",
        sha256=hashlib.sha256(raw).hexdigest(),
        path=FIXTURES / "companyfacts.json",
        cache_hit=False,
    )

    facts = parse_company_facts(snapshot, CompanyIdentity(1234567, "Demo", "ATLS", "Nasdaq"))

    capex = [fact for fact in facts if fact.metric == "capital_expenditures"]
    assert len(capex) == 2
    assert {fact.tag for fact in capex} == {
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    }


def test_latest_metric_prefers_newer_period_over_later_amendment() -> None:
    identity = CompanyIdentity(1234567, "Demo", "ATLS", "Nasdaq")
    facts = parse_company_facts(
        _snapshot("companyfacts.json", COMPANY_FACTS_URL.format(cik=identity.cik)), identity
    )
    revenue = [fact for fact in facts if fact.metric == "revenue"]
    annual, quarter = revenue
    late_amendment = replace(
        annual,
        fact_id="amended-annual",
        filed_date="2025-06-01",
        accession_number="0001234567-25-000099",
    )

    latest = latest_facts_by_metric((quarter, late_amendment))

    assert latest["revenue"].end_date == "2025-03-31"


def test_parsers_reject_response_for_a_different_company() -> None:
    identity = CompanyIdentity(9999999, "Wrong company", "WRNG", "NYSE")

    with pytest.raises(SecDataError, match="does not match requested CIK"):
        parse_submissions(_snapshot("submissions.json", "https://example.test"), identity)
    with pytest.raises(SecDataError, match="does not match requested CIK"):
        parse_company_facts(_snapshot("companyfacts.json", "https://example.test"), identity)


def test_fact_parser_rejects_conflicting_duplicate_context() -> None:
    payload = deepcopy(json.loads(_fixture("companyfacts.json")))
    revenue = payload["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"][
        "units"
    ]["USD"]
    conflict = deepcopy(revenue[-1])
    conflict["val"] += 1
    revenue.append(conflict)
    raw = json.dumps(payload, sort_keys=True).encode()
    snapshot = SecSnapshot(
        payload=payload,
        url=COMPANY_FACTS_URL.format(cik=1234567),
        observed_at="2025-05-02T12:00:00+00:00",
        sha256=hashlib.sha256(raw).hexdigest(),
        path=FIXTURES / "companyfacts.json",
        cache_hit=False,
    )

    with pytest.raises(SecDataError, match="conflicting values"):
        parse_company_facts(snapshot, CompanyIdentity(1234567, "Demo", "ATLS", "Nasdaq"))


def test_cache_rejects_metadata_for_another_url(tmp_path: Path) -> None:
    client = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda *_: _fixture("tickers.json"),
        minimum_interval_seconds=0,
    )
    client.get_json(TICKER_INDEX_URL, cache_key="shared-key", max_age=timedelta(days=1))

    with pytest.raises(SecDataError, match="URL does not match"):
        client.get_json(
            "https://data.sec.gov/other.json",
            cache_key="shared-key",
            max_age=timedelta(days=1),
        )


def test_cache_rejects_snapshot_path_outside_its_cache_directory(tmp_path: Path) -> None:
    client = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda *_: _fixture("tickers.json"),
        minimum_interval_seconds=0,
    )
    client.get_json(TICKER_INDEX_URL, cache_key="safe-key", max_age=timedelta(days=1))
    metadata_path = tmp_path / "raw" / "sec" / "safe-key" / "latest.meta.json"
    metadata = json.loads(metadata_path.read_text("utf-8"))
    metadata["snapshot_file"] = "../outside.json"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(SecDataError, match="unsafe SEC cache snapshot path"):
        client.get_json(TICKER_INDEX_URL, cache_key="safe-key", max_age=timedelta(days=1))


def test_cache_rejects_invalid_observation_time(tmp_path: Path) -> None:
    client = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda *_: _fixture("tickers.json"),
        minimum_interval_seconds=0,
    )
    client.get_json(TICKER_INDEX_URL, cache_key="dated-key", max_age=timedelta(days=1))
    metadata_path = tmp_path / "raw" / "sec" / "dated-key" / "latest.meta.json"
    metadata = json.loads(metadata_path.read_text("utf-8"))
    metadata["observed_at"] = "not-a-timestamp"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(SecDataError, match="invalid observed_at"):
        client.get_json(TICKER_INDEX_URL, cache_key="dated-key", max_age=timedelta(days=1))
