from __future__ import annotations

import math
import statistics
from datetime import date

import polars as pl


def summarize_backtest(equity: pl.DataFrame) -> dict[str, object]:
    active = equity.filter(
        (pl.col("invested_weight_start") > 1e-12)
        | (pl.col("invested_weight_end") > 1e-12)
        | (pl.col("transaction_cost") > 0)
    )
    if active.is_empty():
        raise ValueError("backtest never invested")
    return summarize_returns(
        active,
        return_column="net_return",
        cost_column="transaction_cost",
        turnover_column="turnover",
    )


def summarize_returns(
    frame: pl.DataFrame,
    *,
    return_column: str,
    cost_column: str | None = None,
    turnover_column: str | None = None,
) -> dict[str, object]:
    if frame.is_empty():
        return {"status": "insufficient_data", "observations": 0}
    ordered = frame.sort("date")
    returns = [float(value) for value in ordered[return_column].to_list()]
    dates = ordered["date"].to_list()
    equity_values: list[float] = []
    value = 1.0
    for daily_return in returns:
        value *= 1.0 + daily_return
        equity_values.append(value)
    start_date = dates[0]
    end_date = dates[-1]
    if not isinstance(start_date, date) or not isinstance(end_date, date):
        raise ValueError("metrics require date observations")
    elapsed_days = max((end_date - start_date).days, 1)
    years = elapsed_days / 365.25
    total_return = value - 1.0
    cagr = value ** (1.0 / years) - 1.0 if value > 0 and years > 0 else -1.0
    daily_volatility = statistics.stdev(returns) if len(returns) > 1 else 0.0
    mean_return = statistics.fmean(returns)
    sharpe = mean_return / daily_volatility * math.sqrt(252.0) if daily_volatility else 0.0
    peak = equity_values[0]
    max_drawdown = 0.0
    for equity_value in equity_values:
        peak = max(peak, equity_value)
        max_drawdown = min(max_drawdown, equity_value / peak - 1.0)
    result: dict[str, object] = {
        "status": "complete",
        "observations": len(returns),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "elapsed_years": years,
        "total_return": total_return,
        "cagr": cagr,
        "annualized_volatility": daily_volatility * math.sqrt(252.0),
        "sharpe_zero_risk_free": sharpe,
        "max_drawdown": max_drawdown,
        "best_day": max(returns),
        "worst_day": min(returns),
        "positive_day_fraction": sum(value > 0 for value in returns) / len(returns),
    }
    if cost_column:
        result["total_cost_return_fraction"] = float(ordered[cost_column].sum())
    if turnover_column:
        total_turnover = float(ordered[turnover_column].sum())
        result["total_turnover"] = total_turnover
        result["annualized_turnover"] = total_turnover / years if years else 0.0
    return result
