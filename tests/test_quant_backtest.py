from __future__ import annotations

from datetime import date

import polars as pl

from atlas_finance.quant.backtest import run_portfolio_backtest


def test_next_close_execution_does_not_capture_decision_or_execution_bar_return() -> None:
    features = pl.DataFrame(
        {
            "date": [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)],
            "symbol": ["AAA", "AAA", "AAA"],
            "asset_return": [None, 9.0, 0.10],
        }
    )
    decisions = pl.DataFrame(
        {
            "decision_date": [date(2026, 1, 1)],
            "effective_date": [date(2026, 1, 2)],
            "return_start_date": [date(2026, 1, 3)],
            "symbol": ["AAA"],
            "selected": [True],
            "target_weight": [1.0],
        }
    )

    result = run_portfolio_backtest(features, decisions, transaction_cost_bps=10.0)
    execution = result.equity.filter(pl.col("date") == date(2026, 1, 2)).row(0, named=True)
    first_held = result.equity.filter(pl.col("date") == date(2026, 1, 3)).row(0, named=True)

    assert execution["gross_return"] == 0.0
    assert execution["transaction_cost"] == 0.001
    assert first_held["gross_return"] == 0.10
    assert first_held["transaction_cost"] == 0.0


def test_portfolio_backtest_is_deterministic_and_cost_identity_holds() -> None:
    features = pl.DataFrame(
        {
            "date": [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)],
            "symbol": ["AAA", "AAA", "AAA"],
            "asset_return": [None, 0.01, 0.02],
        }
    )
    decisions = pl.DataFrame(
        {
            "decision_date": [date(2026, 1, 1)],
            "effective_date": [date(2026, 1, 2)],
            "return_start_date": [date(2026, 1, 3)],
            "symbol": ["AAA"],
            "selected": [True],
            "target_weight": [1.0],
        }
    )

    first = run_portfolio_backtest(features, decisions, transaction_cost_bps=5.0)
    second = run_portfolio_backtest(features, decisions, transaction_cost_bps=5.0)

    assert first.equity.equals(second.equity, null_equal=True)
    assert (
        first.equity["net_return"]
        - (first.equity["gross_return"] - first.equity["transaction_cost"])
    ).abs().max() < 1e-12
