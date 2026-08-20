from __future__ import annotations

from atlas_finance.demo_data import generate_demo_prices
from atlas_finance.research import run_momentum_backtest


def test_signal_is_lagged_and_costs_are_applied() -> None:
    prices = generate_demo_prices(periods=60)
    result = run_momentum_backtest(prices, lookback=10, top_n=2, transaction_cost_bps=10)

    first_symbol = result.signals.filter(result.signals["symbol"] == "AAPL_DEMO")
    assert first_symbol["momentum"][10] is not None
    assert first_symbol["signal"][10] is None
    assert first_symbol["signal"][11] == first_symbol["momentum"][10]
    assert result.equity["cost"].sum() > 0
    assert result.equity["equity"].null_count() == 0


def test_backtest_is_deterministic() -> None:
    prices = generate_demo_prices(periods=60)
    first = run_momentum_backtest(prices)
    second = run_momentum_backtest(prices)

    assert first.equity.equals(second.equity)
    assert first.signals.equals(second.signals, null_equal=True)
