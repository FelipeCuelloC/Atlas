from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from atlas_finance.financial_normalizer import (
    FinancialNormalizationPackage,
    NormalizedFinancial,
)
from atlas_finance.storage import Warehouse
from atlas_finance.valuation import (
    ValuationError,
    ValuationScenario,
    build_scenario_valuation,
    load_valuation_scenarios,
)


def _eps_row(value: float = 5.0) -> NormalizedFinancial:
    return NormalizedFinancial(
        row_id="row-eps",
        entity="Atlas Test Corp",
        ticker="ATLS",
        cik=123,
        source_id="SRC-SEC-ABC",
        statement="income_statement",
        line_item_original="EarningsPerShareDiluted",
        line_item_standard="EPS diluted",
        line_item_id="eps_diluted",
        period_end="2025-12-31",
        period_label="FY2025",
        period_type="annual",
        currency="USD",
        units="USD/share",
        source_value=str(value),
        normalized_value=value,
        normalization_method="as_reported",
        source_location="0000000000-25-000001",
        evidence_label="reported_exact",
        confidence="high",
        comparison_status="comparable",
        filed_date="2026-02-01",
        observed_at="2026-02-01T12:00:00+00:00",
        source_hash="a" * 64,
        normalization_note="fixture",
    )


def _package(row: NormalizedFinancial | None) -> FinancialNormalizationPackage:
    return FinancialNormalizationPackage(
        rows=(row,) if row else (),
        ratios=(),
        sources=(),
        conflicts=(),
        flags=(),
        checks=(),
        readiness="ready",
        as_of="2026-03-01",
    )


def test_scenario_valuation_is_deterministic_and_source_linked() -> None:
    scenario = ValuationScenario("base", "Base", 10.0, 20.0, 10.0, 5)

    package = build_scenario_valuation(_package(_eps_row()), ticker="ATLS", scenarios=(scenario,))

    result = package.scenarios[0]
    assert package.status == "ready"
    assert result.future_eps == pytest.approx(5.0 * 1.1**5)
    assert result.present_value_per_share == pytest.approx(100.0)
    assert result.input_row_ids == "row-eps"
    assert result.source_ids == "SRC-SEC-ABC"
    assert result.evidence_label == "derived_scenario"
    assert result.confidence == "exploratory_not_target_price"


@pytest.mark.parametrize("row", [None, replace(_eps_row(), normalized_value=-1.0)])
def test_scenario_valuation_refuses_inapplicable_eps(row: NormalizedFinancial | None) -> None:
    package = build_scenario_valuation(_package(row), ticker="ATLS")

    assert package.status == "unavailable"
    assert package.scenarios == ()
    assert package.reason


def test_scenario_configuration_is_validated(tmp_path: Path) -> None:
    path = tmp_path / "scenarios.json"
    path.write_text(
        json.dumps(
            {
                "scenarios": [
                    {
                        "scenario_id": "bad",
                        "name": "Bad",
                        "eps_growth_pct": -100,
                        "exit_pe": 10,
                        "discount_rate_pct": 10,
                        "horizon_years": 5,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValuationError, match="greater than -100"):
        load_valuation_scenarios(path)


def test_ready_scenario_rows_can_be_persisted(tmp_path: Path) -> None:
    package = build_scenario_valuation(
        _package(_eps_row()),
        ticker="ATLS",
        scenarios=(ValuationScenario("base", "Base", 5.0, 20.0, 10.0, 5),),
    )
    warehouse = Warehouse(tmp_path / "atlas.duckdb")
    warehouse.initialize()

    warehouse.record_research_analysis(
        research_run_id="research-1",
        valuations=package.scenarios,
        alerts=(),
    )

    with warehouse.connect() as connection:
        row = connection.execute(
            "SELECT scenario_id, input_row_ids, source_ids FROM scenario_valuations"
        ).fetchone()
    assert row == ("base", "row-eps", "SRC-SEC-ABC")
