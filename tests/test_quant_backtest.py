from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from atlas_finance.quant.backtest import BacktestError, run_portfolio_backtest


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


def test_verified_delisting_exit_liquidates_after_terminal_return() -> None:
    features = pl.DataFrame(
        {
            "date": [
                date(2026, 1, 1),
                date(2026, 1, 1),
                date(2026, 1, 2),
                date(2026, 1, 2),
                date(2026, 1, 3),
                date(2026, 1, 3),
                date(2026, 1, 4),
            ],
            "symbol": ["AAA", "BBB", "AAA", "BBB", "AAA", "BBB", "BBB"],
            "asset_return": [None, None, 0.01, 0.0, -0.20, 0.0, 0.0],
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
    exits = pl.DataFrame(
        {
            "symbol": ["AAA"],
            "delisting_date": [date(2026, 1, 4)],
            "last_trade_date": [date(2026, 1, 3)],
            "previous_trade_date": [date(2026, 1, 2)],
            "price_source_hash": ["a" * 64],
            "status": ["complete"],
        }
    )

    with pytest.raises(BacktestError, match="held assets have no close-to-close return"):
        run_portfolio_backtest(features, decisions, transaction_cost_bps=10.0)

    result = run_portfolio_backtest(
        features,
        decisions,
        transaction_cost_bps=10.0,
        exit_events=exits,
    )
    terminal = result.equity.filter(pl.col("date") == date(2026, 1, 3)).row(
        0, named=True
    )
    after_exit = result.equity.filter(pl.col("date") == date(2026, 1, 4)).row(
        0, named=True
    )
    forced = result.trades.filter(pl.col("event_type") == "forced_delisting_exit").row(
        0, named=True
    )

    assert terminal["gross_return"] == pytest.approx(-0.20)
    assert terminal["transaction_cost"] == pytest.approx(0.001)
    assert terminal["invested_weight_end"] == pytest.approx(0.0)
    assert after_exit["missing_held_returns"] == 0
    assert after_exit["invested_weight_start"] == pytest.approx(0.0)
    assert forced["date"] == date(2026, 1, 3)
    assert forced["decision_date"] == date(2026, 1, 2)
    assert forced["target_weight"] == pytest.approx(0.0)
    assert forced["delisting_date"] == date(2026, 1, 4)
    assert forced["exit_source_hash"] == "a" * 64


def test_incomplete_delisting_event_is_rejected() -> None:
    features = pl.DataFrame(
        {
            "date": [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)],
            "symbol": ["AAA", "AAA", "AAA"],
            "asset_return": [None, 0.0, -0.1],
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
    exits = pl.DataFrame(
        {
            "symbol": ["AAA"],
            "delisting_date": [date(2026, 1, 3)],
            "last_trade_date": [date(2026, 1, 3)],
            "previous_trade_date": [date(2026, 1, 2)],
            "price_source_hash": ["a" * 64],
            "status": ["stale_exit_price"],
        }
    )

    with pytest.raises(BacktestError, match="status=complete"):
        run_portfolio_backtest(
            features,
            decisions,
            transaction_cost_bps=10.0,
            exit_events=exits,
        )
