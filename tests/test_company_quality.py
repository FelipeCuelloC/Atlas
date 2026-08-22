from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from atlas_finance.company_quality import validate_company_bundle
from atlas_finance.connectors.sec import (
    COMPANY_FACTS_URL,
    SUBMISSIONS_URL,
    CompanyBundle,
    CompanyIdentity,
    SecSnapshot,
    parse_company_facts,
    parse_submissions,
)

FIXTURES = Path(__file__).parent / "fixtures" / "sec"


def _snapshot(name: str, url: str) -> SecSnapshot:
    raw = (FIXTURES / name).read_bytes()
    return SecSnapshot(
        payload=json.loads(raw),
        url=url,
        observed_at="2025-05-02T12:00:00+00:00",
        sha256=hashlib.sha256(raw).hexdigest(),
        path=FIXTURES / name,
        cache_hit=False,
    )


def _bundle() -> CompanyBundle:
    identity = CompanyIdentity(1234567, "ATLAS DEMO CORP", "ATLS", "Nasdaq")
    ticker_snapshot = _snapshot("tickers.json", "https://www.sec.gov/files/tickers.json")
    submissions = _snapshot("submissions.json", SUBMISSIONS_URL.format(cik=identity.cik))
    company_facts = _snapshot("companyfacts.json", COMPANY_FACTS_URL.format(cik=identity.cik))
    profile, filings = parse_submissions(submissions, identity)
    facts = parse_company_facts(company_facts, identity)
    return CompanyBundle(profile, filings, facts, (ticker_snapshot, submissions, company_facts))


def test_valid_company_bundle_passes_quality_gate() -> None:
    report = validate_company_bundle(_bundle(), now=datetime(2025, 5, 2, 13, tzinfo=UTC))

    assert report.is_valid
    assert report.facts == 13
    assert report.metrics == 11
    assert report.stale_snapshots == 0
    assert report.to_dict()["duplicate_fact_rate"] == 0


def test_quality_gate_rejects_cross_company_fact() -> None:
    bundle = _bundle()
    mismatched = replace(bundle.facts[0], cik=9999999)
    damaged = replace(bundle, facts=(mismatched, *bundle.facts[1:]))

    report = validate_company_bundle(damaged)

    assert not report.is_valid
    assert any("does not match" in error for error in report.errors)


def test_quality_gate_rejects_fact_available_before_period_end() -> None:
    bundle = _bundle()
    impossible = replace(bundle.facts[0], filed_date="2020-01-01")
    damaged = replace(bundle, facts=(impossible, *bundle.facts[1:]))

    report = validate_company_bundle(damaged)

    assert not report.is_valid
    assert report.invalid_date_rows == 1


def test_quality_gate_warns_when_source_snapshots_are_stale() -> None:
    report = validate_company_bundle(_bundle(), now=datetime(2026, 5, 2, 13, tzinfo=UTC))

    assert report.is_valid
    assert report.stale_snapshots == 3
    assert any("freshness target" in warning for warning in report.warnings)


def test_quality_gate_rejects_untraceable_profile() -> None:
    bundle = _bundle()
    damaged = replace(bundle, profile=replace(bundle.profile, source_hash="0" * 64))

    report = validate_company_bundle(damaged)

    assert not report.is_valid
    assert report.broken_source_links == 1
