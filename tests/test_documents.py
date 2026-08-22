from __future__ import annotations

from datetime import date
from pathlib import Path

from atlas_finance.connectors.sec import RecentFiling, SecClient
from atlas_finance.documents import (
    build_document_evidence,
    chunk_document_text,
    extract_html_text,
    select_research_filings,
)


def _filing(form: str, filed: str, accession: str) -> RecentFiling:
    document = f"atlas-{form.lower().replace('-', '')}.htm"
    return RecentFiling(
        cik=1234567,
        accession_number=accession,
        filing_date=filed,
        report_date=filed,
        acceptance_datetime=f"{filed}T12:00:00.000Z",
        form=form,
        primary_document=document,
        description=f"Atlas {form}",
        document_url=f"https://www.sec.gov/Archives/edgar/data/1234567/{accession}/{document}",
        source_url="https://data.sec.gov/submissions/CIK0001234567.json",
        source_hash="a" * 64,
        observed_at="2025-06-01T12:00:00+00:00",
    )


def _document_bytes(form: str) -> bytes:
    words = " ".join(f"word{index}" for index in range(420))
    return (
        "<html><head><style>secret</style></head><body>"
        f"<h1>Item 1. Business</h1><p>{form} official narrative {words}</p>"
        "<script>ignore me</script><div style='display:none'>hidden fact</div>"
        "<h2>Item 1A. Risk Factors</h2><p>Risk discussion remains source text.</p>"
        "</body></html>"
    ).encode()


def test_select_research_filings_respects_as_of_and_reports_missing_family() -> None:
    filings = (
        _filing("10-K", "2024-02-01", "0001"),
        _filing("10-Q", "2025-05-01", "0002"),
        _filing("8-K", "2025-07-01", "0003"),
    )

    selected, missing = select_research_filings(filings, as_of=date(2025, 6, 1))

    assert [filing.form for filing in selected] == ["10-K", "10-Q"]
    assert missing == ("8-K",)


def test_html_extraction_omits_hidden_content_and_creates_citable_chunks() -> None:
    raw = _document_bytes("10-K")
    text = extract_html_text(raw)
    filing = _filing("10-K", "2025-02-01", "0004")

    fragments, truncated = chunk_document_text(
        text,
        document_id="doc-1",
        ticker="ATLS",
        cik=1234567,
        filing=filing,
        source_hash="b" * 64,
        observed_at="2025-06-01T12:00:00+00:00",
        chunk_words=100,
        overlap_words=20,
        max_fragments=20,
    )

    assert "ignore me" not in text
    assert "hidden fact" not in text
    assert len(fragments) >= 5
    assert truncated is False
    assert fragments[0].section.startswith("Item 1.")
    assert any(fragment.section.startswith("Item 1A.") for fragment in fragments)
    assert all(fragment.document_url == filing.document_url for fragment in fragments)
    assert all(fragment.evidence_label == "fact_source_reported" for fragment in fragments)
    assert len({fragment.fragment_id for fragment in fragments}) == len(fragments)


def test_document_evidence_reuses_verified_cache_offline(tmp_path: Path) -> None:
    filings = (
        _filing("10-K", "2025-02-01", "0005"),
        _filing("10-Q", "2025-05-01", "0006"),
        _filing("8-K", "2025-05-15", "0007"),
    )
    responses = {filing.document_url: _document_bytes(filing.form) for filing in filings}
    calls: list[str] = []

    def transport(url: str, _headers: dict[str, str], _timeout: float) -> bytes:
        calls.append(url)
        return responses[url]

    client = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=transport,
        minimum_interval_seconds=0,
    )
    first = build_document_evidence(
        tmp_path,
        ticker="ATLS",
        cik=1234567,
        filings=filings,
        client=client,
        as_of=date(2025, 6, 1),
    )
    offline_client = SecClient(
        tmp_path,
        user_agent=None,
        transport=lambda *_: (_ for _ in ()).throw(AssertionError("network used")),
        minimum_interval_seconds=0,
    )
    second = build_document_evidence(
        tmp_path,
        ticker="ATLS",
        cik=1234567,
        filings=filings,
        client=offline_client,
        as_of=date(2025, 6, 1),
        offline=True,
    )

    assert len(calls) == 3
    assert len(first.documents) == 3
    assert first.missing_families == ()
    assert all(document.cache_hit for document in second.documents)
    assert [document.source_hash for document in first.documents] == [
        document.source_hash for document in second.documents
    ]
