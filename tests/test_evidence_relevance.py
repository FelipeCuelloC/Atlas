from __future__ import annotations

from dataclasses import replace

from atlas_finance.documents import EvidenceFragment
from atlas_finance.evidence_relevance import select_relevant_evidence


def _fragment(fragment_id: str, section: str, text: str) -> EvidenceFragment:
    return EvidenceFragment(
        fragment_id=fragment_id,
        document_id="doc",
        ticker="AAPL",
        cik=320193,
        accession_number="0000320193-26-000001",
        form="10-K",
        filing_date="2026-07-31",
        report_date="2026-06-30",
        document_url="https://www.sec.gov/Archives/aapl.htm",
        source_hash="a" * 64,
        observed_at="2026-08-01T00:00:00+00:00",
        section=section,
        chunk_index=0,
        char_start=0,
        char_end=len(text),
        text=text,
        evidence_label="fact_source_reported",
        confidence="high",
    )


def test_sec_does_not_match_security_as_a_substring() -> None:
    security = _fragment(
        "security",
        "Item 1C. Cybersecurity",
        "Cybersecurity and information security controls are described here.",
    )
    equity = _fragment(
        "equity",
        "Item 8. Financial Statements",
        "Total shareholders' equity was presented for comparative periods.",
    )

    selected, assessment = select_relevant_evidence(
        "equity has conflicting values in comparative SEC filings.",
        (security, equity),
        2,
    )

    assert [fragment.fragment_id for fragment in selected] == ["equity"]
    assert assessment.question_terms == ("equity",)
    assert assessment.status == "adequate"


def test_snake_case_question_prioritizes_exact_financial_phrase() -> None:
    generic = _fragment("generic", "Item 1.", "The company reported general income trends.")
    net_income = _fragment(
        "net-income",
        "Item 8. Financial Statements",
        "Net income was 93,736 and operating income was reported separately.",
    )

    selected, assessment = select_relevant_evidence(
        "net_income has conflicting values in comparative SEC filings.",
        (generic, net_income),
        2,
    )

    assert selected[0].fragment_id == "net-income"
    assert assessment.question_terms == ("net", "income")
    assert assessment.selected_fragments[0].phrase_match is True
    assert assessment.question_term_coverage == 1.0


def test_plural_financial_terms_are_canonicalized() -> None:
    balance_sheet = _fragment(
        "balance",
        "Item 8. Balance Sheets",
        "Total assets and total liabilities are shown in the consolidated balance sheet.",
    )

    selected, assessment = select_relevant_evidence(
        "liabilities has conflicting values in comparative SEC filings.",
        (balance_sheet,),
        1,
    )

    assert selected == (balance_sheet,)
    assert assessment.question_terms == ("liability",)
    assert assessment.matched_question_terms == ("liability",)


def test_irrelevant_fragments_are_not_used_to_fill_the_budget() -> None:
    revenue = _fragment("revenue", "Item 8.", "Net sales revenue increased in the period.")
    security = _fragment("security", "Item 1C.", "Cybersecurity governance and controls.")

    selected, assessment = select_relevant_evidence(
        "revenue has conflicting values in comparative SEC filings.",
        (security, revenue),
        4,
    )

    assert selected == (revenue,)
    assert assessment.eligible_fragments == 1


def test_gate_fails_when_no_specific_term_has_evidence() -> None:
    fragment = _fragment("risk", "Item 1A.", "Supply chain risk remains material.")

    selected, assessment = select_relevant_evidence(
        "diluted_eps has conflicting values in comparative SEC filings.",
        (fragment,),
        4,
    )

    assert selected == ()
    assert assessment.status == "insufficient_relevance"
    assert assessment.best_score == 0


def test_ranking_is_stable_and_deduplicates_fragment_ids() -> None:
    first = _fragment("same", "Item 8.", "Assets are listed.")
    duplicate = replace(first, text="Assets assets assets.")
    second = _fragment("second", "Item 8.", "Assets are also listed.")

    selected, _ = select_relevant_evidence("assets?", (first, duplicate, second), 2)

    assert [fragment.fragment_id for fragment in selected] == ["same", "second"]


def test_financial_statement_context_outranks_incidental_risk_factor_use() -> None:
    risk = _fragment(
        "risk",
        "Item 1A. Risk Factors",
        "Inventory and other assets assets assets may be written down.",
    )
    balance_sheet = _fragment(
        "balance",
        "Item 8. Financial Statements and Supplementary Data",
        "Total assets were 383,266 compared with 359,241.",
    )

    selected, assessment = select_relevant_evidence(
        "assets conflicting values", (risk, balance_sheet), 2
    )

    assert selected[0] == balance_sheet
    assert assessment.selected_fragments[0].financial_statement_context is True


def test_template_metadata_and_numbers_do_not_dilute_question_coverage() -> None:
    shares = _fragment(
        "shares",
        "Item 8. Financial Statements",
        "Shares outstanding were reported for the comparative dates.",
    )

    _, assessment = select_relevant_evidence(
        "shares_outstanding has 0 normalized annual periods; target is 5.",
        (shares,),
        1,
    )

    assert assessment.question_terms == ("share", "outstanding")
    assert assessment.question_term_coverage == 1.0
