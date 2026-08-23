from __future__ import annotations

from datetime import date

import pytest

from atlas_finance.connectors.sec import FundamentalFact
from atlas_finance.quant.fundamentals import build_point_in_time_fundamentals


def _fact(
    fact_id: str,
    metric: str,
    value: float,
    *,
    year: int,
    filed: str,
) -> FundamentalFact:
    start = f"{year}-01-01" if metric in {"revenue", "operating_income", "net_income"} else None
    return FundamentalFact(
        fact_id=fact_id,
        cik=1,
        ticker="AAA",
        metric=metric,
        label=metric,
        taxonomy="us-gaap",
        tag=metric,
        unit="USD",
        start_date=start,
        end_date=f"{year}-12-31",
        filed_date=filed,
        accession_number=f"accession-{fact_id}",
        form="10-K",
        fiscal_year=year,
        fiscal_period="FY",
        frame=None,
        value=value,
        source_url="https://data.sec.gov/fixture",
        source_hash=(str(year)[-1] * 64),
        observed_at="2026-01-01T00:00:00+00:00",
    )


def _annual_facts() -> tuple[FundamentalFact, ...]:
    rows: list[FundamentalFact] = []
    for year, filed, revenue, operating, income, assets in (
        (2022, "2023-02-10", 80.0, 8.0, 4.0, 160.0),
        (2023, "2024-02-10", 100.0, 20.0, 10.0, 200.0),
    ):
        rows.extend(
            (
                _fact(f"revenue-{year}", "revenue", revenue, year=year, filed=filed),
                _fact(
                    f"operating-{year}",
                    "operating_income",
                    operating,
                    year=year,
                    filed=filed,
                ),
                _fact(f"income-{year}", "net_income", income, year=year, filed=filed),
                _fact(f"assets-{year}", "assets", assets, year=year, filed=filed),
            )
        )
    return tuple(rows)


def test_same_day_filing_is_not_available_to_a_decision() -> None:
    table = build_point_in_time_fundamentals(
        {"AAA": _annual_facts()},
        decision_dates=[date(2024, 2, 10), date(2024, 2, 11)],
    )

    assert table["decision_date"].to_list() == [date(2024, 2, 11)]
    row = table.row(0, named=True)
    assert row["operating_margin"] == pytest.approx(20.0)
    assert row["net_margin"] == pytest.approx(10.0)
    assert row["revenue_growth"] == pytest.approx(25.0)
    assert row["fundamental_filed_date"] == date(2024, 2, 10)
    assert row["fundamental_available_date"] == date(2024, 2, 11)


def test_later_restatement_changes_only_later_decisions() -> None:
    restated = _fact(
        "revenue-2023-restated",
        "revenue",
        125.0,
        year=2023,
        filed="2024-04-15",
    )
    table = build_point_in_time_fundamentals(
        {"AAA": (*_annual_facts(), restated)},
        decision_dates=[date(2024, 3, 31), date(2024, 4, 16)],
    )

    before, after = table.sort("decision_date").to_dicts()
    assert before["revenue_growth"] == pytest.approx(25.0)
    assert after["revenue_growth"] == pytest.approx(56.25)
    assert before["fundamental_filed_date"] == date(2024, 2, 10)
    assert after["fundamental_filed_date"] == date(2024, 4, 15)
