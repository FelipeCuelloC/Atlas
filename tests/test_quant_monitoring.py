from __future__ import annotations

from pathlib import Path

import polars as pl

from atlas_finance.quant.monitoring import build_quant_monitoring


def _comparison(sharpe: float = 1.0) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {
                "strategy_id": f"strategy_{index}",
                "status": "complete",
                "cagr": 0.10,
                "sharpe_zero_risk_free": sharpe,
                "max_drawdown": -0.20,
                "annualized_turnover": 1.0,
            }
            for index in range(3)
        ]
    )


def test_monitoring_establishes_baseline_without_claiming_readiness() -> None:
    payload = build_quant_monitoring(
        _comparison(),
        pl.DataFrame(
            [{"strategy_id": "strategy_0", "sharpe_zero_risk_free": 0.5}]
        ),
        fundamental_coverage={"complete_fraction": 0.75},
        previous_run_dir=None,
    )

    assert payload["status"] == "baseline_established"
    assert payload["investment_ready"] is False
    assert payload["recommendation"] is None


def test_monitoring_flags_material_sharpe_degradation(tmp_path: Path) -> None:
    previous = tmp_path / "quant-previous"
    previous.mkdir()
    _comparison(sharpe=1.0).write_csv(previous / "strategy_comparison.csv")

    payload = build_quant_monitoring(
        _comparison(sharpe=0.2),
        pl.DataFrame(
            [{"strategy_id": "strategy_0", "sharpe_zero_risk_free": -0.1}]
        ),
        fundamental_coverage={"complete_fraction": 0.75},
        previous_run_dir=previous,
    )

    assert payload["status"] == "watch"
    assert any("strategy_degradation" in alert["id"] for alert in payload["alerts"])


def test_monitoring_flags_capacity_deterioration(tmp_path: Path) -> None:
    previous = tmp_path / "quant-previous"
    previous.mkdir()
    _comparison().write_csv(previous / "strategy_comparison.csv")
    previous_capacity = pl.DataFrame(
        [
            {
                "strategy_id": "strategy_0",
                "aum_usd": 1_000_000.0,
                "coverage_fraction": 1.0,
                "max_participation_rate": 0.002,
                "breach_rows": 0,
            }
        ]
    )
    previous_capacity.write_csv(previous / "capacity_summary.csv")
    current_capacity = previous_capacity.with_columns(
        pl.lit(0.006).alias("max_participation_rate"),
        pl.lit(3).alias("breach_rows"),
    )

    payload = build_quant_monitoring(
        _comparison(),
        pl.DataFrame(
            [{"strategy_id": "strategy_0", "sharpe_zero_risk_free": 0.5}]
        ),
        fundamental_coverage={"complete_fraction": 0.75},
        previous_run_dir=previous,
        capacity_summary=current_capacity,
    )

    assert payload["status"] == "watch"
    assert payload["capacity_baseline"] == "compared"
    assert any("capacity_degradation" in alert["id"] for alert in payload["alerts"])
