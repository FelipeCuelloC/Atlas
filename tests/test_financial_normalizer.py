from __future__ import annotations

from datetime import date

import pytest

from atlas_finance.connectors.sec import FundamentalFact
from atlas_finance.financial_normalizer import normalize_financials


def _fact(
    *,
    fact_id: str,
    metric: str,
    value: float,
    start: str | None,
    end: str,
    filed: str,
    form: str,
    fiscal_year: int,
    fiscal_period: str,
    unit: str = "USD",
    source_hash: str = "a" * 64,
) -> FundamentalFact:
    return FundamentalFact(
        fact_id=fact_id,
        cik=320193,
        ticker="AAPL",
        metric=metric,
        label=metric.replace("_", " ").title(),
        taxonomy="us-gaap",
        tag=f"Test{metric.title()}",
        unit=unit,
        start_date=start,
        end_date=end,
        filed_date=filed,
        accession_number=f"0000320193-{fact_id}",
        form=form,
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        frame=None,
        value=value,
        source_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json",
        source_hash=source_hash,
        observed_at="2025-03-01T12:00:00+00:00",
    )


def _normalize(*facts: FundamentalFact, as_of: date = date(2025, 3, 1)):
    return normalize_financials(
        entity="Apple Inc.",
        ticker="AAPL",
        cik=320193,
        facts=tuple(facts),
        as_of=as_of,
    )


def test_derives_discrete_quarters_from_ytd_and_annual_facts() -> None:
    package = _normalize(
        _fact(
            fact_id="fy",
            metric="revenue",
            value=1_000_000_000,
            start="2024-01-01",
            end="2024-12-31",
            filed="2025-02-01",
            form="10-K",
            fiscal_year=2024,
            fiscal_period="FY",
        ),
        _fact(
            fact_id="q1",
            metric="revenue",
            value=200_000_000,
            start="2024-01-01",
            end="2024-03-31",
            filed="2024-05-01",
            form="10-Q",
            fiscal_year=2024,
            fiscal_period="Q1",
        ),
        _fact(
            fact_id="q2ytd",
            metric="revenue",
            value=450_000_000,
            start="2024-01-01",
            end="2024-06-30",
            filed="2024-08-01",
            form="10-Q",
            fiscal_year=2024,
            fiscal_period="Q2",
        ),
        _fact(
            fact_id="q3ytd",
            metric="revenue",
            value=700_000_000,
            start="2024-01-01",
            end="2024-09-30",
            filed="2024-11-01",
            form="10-Q",
            fiscal_year=2024,
            fiscal_period="Q3",
        ),
    )

    quarters = {
        row.period_label: row
        for row in package.rows
        if row.line_item_id == "revenue" and row.period_type == "quarterly"
    }
    assert quarters["Q1 FY2024"].normalized_value == pytest.approx(200.0)
    assert quarters["Q2 FY2024"].normalized_value == pytest.approx(250.0)
    assert quarters["Q3 FY2024"].normalized_value == pytest.approx(250.0)
    assert quarters["Q4 FY2024"].normalized_value == pytest.approx(300.0)
    assert quarters["Q1 FY2024"].evidence_label == "fact_source_reported"
    assert quarters["Q4 FY2024"].evidence_label == "derived_calculation"
    assert sum("derivation arithmetic" in check.test for check in package.checks) == 3
    assert all(check.result == "pass" for check in package.checks)


def test_capex_is_normalized_as_a_negative_cash_outflow() -> None:
    package = _normalize(
        _fact(
            fact_id="capex-fy",
            metric="capital_expenditures",
            value=100_000_000,
            start="2024-01-01",
            end="2024-12-31",
            filed="2025-02-01",
            form="10-K",
            fiscal_year=2024,
            fiscal_period="FY",
        )
    )

    annual = next(row for row in package.rows if row.period_type == "annual")
    assert annual.normalized_value == pytest.approx(-100.0)
    assert annual.units == "$mm"
    assert annual.normalization_method == "scaled_or_sign_normalized"


def test_missing_liabilities_are_derived_from_accounting_equation() -> None:
    package = _normalize(
        _fact(
            fact_id="assets-fy",
            metric="assets",
            value=1_000_000_000,
            start=None,
            end="2024-12-31",
            filed="2025-02-01",
            form="10-K",
            fiscal_year=2024,
            fiscal_period="FY",
        ),
        _fact(
            fact_id="equity-fy",
            metric="equity",
            value=400_000_000,
            start=None,
            end="2024-12-31",
            filed="2025-02-01",
            form="10-K",
            fiscal_year=2024,
            fiscal_period="FY",
        ),
    )

    liabilities = [row for row in package.rows if row.line_item_id == "total_liabilities"]
    assert len(liabilities) == 2
    assert all(row.normalized_value == pytest.approx(600.0) for row in liabilities)
    assert all(row.evidence_label == "derived_calculation" for row in liabilities)
    assert sum(check.test == "assets = liabilities + equity" for check in package.checks) == 2


def test_as_of_cutoff_excludes_later_refiling_and_conflict() -> None:
    original = _fact(
        fact_id="q1-original",
        metric="revenue",
        value=200_000_000,
        start="2024-01-01",
        end="2024-03-31",
        filed="2024-05-01",
        form="10-Q",
        fiscal_year=2024,
        fiscal_period="Q1",
    )
    amendment = _fact(
        fact_id="q1-amended",
        metric="revenue",
        value=210_000_000,
        start="2024-01-01",
        end="2024-03-31",
        filed="2025-02-15",
        form="10-Q/A",
        fiscal_year=2024,
        fiscal_period="Q1",
    )

    before = _normalize(original, amendment, as_of=date(2025, 1, 1))
    before_q1 = next(row for row in before.rows if row.period_type == "quarterly")
    assert before_q1.normalized_value == pytest.approx(200.0)
    assert before.conflicts == ()

    after = _normalize(original, amendment, as_of=date(2025, 3, 1))
    after_q1 = next(row for row in after.rows if row.period_type == "quarterly")
    assert after_q1.normalized_value == pytest.approx(210.0)
    assert len(after.conflicts) == 1
    assert any(flag.area == "source_conflict" for flag in after.flags)


def test_later_comparative_value_keeps_original_economic_period_classification() -> None:
    annual = _fact(
        fact_id="assets-fy",
        metric="assets",
        value=1_000_000_000,
        start=None,
        end="2024-12-31",
        filed="2025-02-01",
        form="10-K",
        fiscal_year=2024,
        fiscal_period="FY",
    )
    later_comparative = _fact(
        fact_id="assets-comparative",
        metric="assets",
        value=1_010_000_000,
        start=None,
        end="2024-12-31",
        filed="2025-05-01",
        form="10-Q",
        fiscal_year=2025,
        fiscal_period="Q1",
    )

    package = _normalize(annual, later_comparative, as_of=date(2025, 6, 1))

    annual_row = next(row for row in package.rows if row.period_type == "annual")
    quarter_row = next(row for row in package.rows if row.period_type == "quarterly")
    assert annual_row.period_label == "FY2024"
    assert quarter_row.period_label == "Q4 FY2024"
    assert annual_row.normalized_value == pytest.approx(1_010.0)
    assert annual_row.filed_date == "2025-05-01"
    assert annual_row.source_location.startswith("10-Q ")


def test_limits_history_per_metric_and_period_type() -> None:
    facts: list[FundamentalFact] = []
    for year in range(2019, 2025):
        facts.append(
            _fact(
                fact_id=f"fy-{year}",
                metric="revenue",
                value=float(year * 1_000_000),
                start=f"{year}-01-01",
                end=f"{year}-12-31",
                filed=f"{year + 1}-02-01",
                form="10-K",
                fiscal_year=year,
                fiscal_period="FY",
            )
        )
    for year in (2022, 2023, 2024):
        for quarter, month, day in (("Q1", 3, 31), ("Q2", 6, 30), ("Q3", 9, 30)):
            facts.append(
                _fact(
                    fact_id=f"{quarter}-{year}",
                    metric="operating_income",
                    value=float(year * 1_000_000),
                    start=f"{year}-{month - 2:02d}-01",
                    end=f"{year}-{month:02d}-{day}",
                    filed=f"{year}-{min(month + 2, 12):02d}-15",
                    form="10-Q",
                    fiscal_year=year,
                    fiscal_period=quarter,
                )
            )

    package = _normalize(*facts, as_of=date(2026, 1, 1))
    annual = [
        row for row in package.rows if row.line_item_id == "revenue" and row.period_type == "annual"
    ]
    quarters = [
        row
        for row in package.rows
        if row.line_item_id == "operating_income" and row.period_type == "quarterly"
    ]
    assert len(annual) == 5
    assert min(row.period_end for row in annual) == "2020-12-31"
    assert len(quarters) == 8
    assert min(row.period_end for row in quarters) == "2022-06-30"


def test_ratios_are_deterministic_and_link_to_normalized_inputs() -> None:
    facts: list[FundamentalFact] = []
    values = {
        2023: {
            "revenue": 800_000_000,
            "operating_income": 160_000_000,
            "net_income": 80_000_000,
            "operating_cash_flow": 100_000_000,
            "capital_expenditures": 20_000_000,
            "assets": 800_000_000,
            "liabilities": 400_000_000,
            "equity": 400_000_000,
        },
        2024: {
            "revenue": 1_000_000_000,
            "operating_income": 200_000_000,
            "net_income": 100_000_000,
            "operating_cash_flow": 150_000_000,
            "capital_expenditures": 50_000_000,
            "assets": 1_000_000_000,
            "liabilities": 500_000_000,
            "equity": 500_000_000,
        },
    }
    duration_metrics = {
        "revenue",
        "operating_income",
        "net_income",
        "operating_cash_flow",
        "capital_expenditures",
    }
    for year, metrics in values.items():
        for metric, value in metrics.items():
            facts.append(
                _fact(
                    fact_id=f"{metric}-{year}",
                    metric=metric,
                    value=value,
                    start=f"{year}-01-01" if metric in duration_metrics else None,
                    end=f"{year}-12-31",
                    filed=f"{year + 1}-02-01",
                    form="10-K",
                    fiscal_year=year,
                    fiscal_period="FY",
                )
            )

    package = _normalize(*facts, as_of=date(2025, 3, 1))
    ratios = {(ratio.ratio_id, ratio.period_label): ratio for ratio in package.ratios}

    assert ratios[("operating_margin", "FY2024")].value == pytest.approx(20.0)
    assert ratios[("net_margin", "FY2024")].value == pytest.approx(10.0)
    assert ratios[("free_cash_flow", "FY2024")].value == pytest.approx(100.0)
    assert ratios[("free_cash_flow_margin", "FY2024")].value == pytest.approx(10.0)
    assert ratios[("liabilities_to_assets", "FY2024")].value == pytest.approx(50.0)
    assert ratios[("revenue_growth", "FY2024")].value == pytest.approx(25.0)
    assert ratios[("return_on_assets", "FY2024")].value == pytest.approx(100 / 9)
    assert ratios[("return_on_equity", "FY2024")].value == pytest.approx(200 / 9)
    assert ratios[("asset_turnover", "FY2024")].value == pytest.approx(10 / 9)
    assert ratios[("free_cash_flow", "FY2024")].evidence_label == "derived_calculation"
    normalized_ids = {row.row_id for row in package.rows}
    assert set(ratios[("return_on_assets", "FY2024")].input_row_ids.split(";")) <= (normalized_ids)
    assert all(check.result == "pass" for check in package.checks)


def test_empty_input_is_not_ready_and_has_a_source_blocker() -> None:
    package = _normalize()

    assert package.readiness == "not_ready"
    assert any(flag.severity == "blocker" for flag in package.flags)
    assert package.sources == ()
    assert package.rows == ()
