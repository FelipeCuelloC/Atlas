from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import polars as pl


class BacktestError(ValueError):
    """Raised when a portfolio simulation violates its deterministic contract."""


@dataclass(frozen=True)
class PortfolioBacktest:
    equity: pl.DataFrame
    trades: pl.DataFrame
    positions: pl.DataFrame


def run_portfolio_backtest(
    features: pl.DataFrame,
    decisions: pl.DataFrame,
    *,
    transaction_cost_bps: float,
) -> PortfolioBacktest:
    if transaction_cost_bps < 0:
        raise BacktestError("transaction_cost_bps cannot be negative")
    if decisions.is_empty():
        raise BacktestError("decision schedule is empty")

    returns_by_date: dict[date, dict[str, float | None]] = {}
    all_symbols = sorted(str(value) for value in features["symbol"].unique().to_list())
    for row in features.select("date", "symbol", "asset_return").iter_rows(named=True):
        value = row["asset_return"]
        returns_by_date.setdefault(row["date"], {})[str(row["symbol"])] = (
            float(value) if value is not None else None
        )
    target_by_date: dict[date, tuple[date, dict[str, float]]] = {}
    selected = decisions.filter(pl.col("selected"))
    for effective_date in sorted(set(selected["effective_date"].to_list())):
        rows = selected.filter(pl.col("effective_date") == effective_date)
        decision_dates = set(rows["decision_date"].to_list())
        if len(decision_dates) != 1:
            raise BacktestError("an effective date maps to multiple decision dates")
        target = {
            str(row["symbol"]): float(row["target_weight"])
            for row in rows.select("symbol", "target_weight").iter_rows(named=True)
        }
        _validate_target(target)
        target_by_date[effective_date] = (next(iter(decision_dates)), target)

    weights: dict[str, float] = {}
    cash_weight = 1.0
    equity_value = 1.0
    equity_rows: list[dict[str, object]] = []
    trade_rows: list[dict[str, object]] = []
    position_rows: list[dict[str, object]] = []
    cost_rate = transaction_cost_bps / 10_000.0

    for current_date in sorted(returns_by_date):
        daily_returns = returns_by_date[current_date]
        missing_held = [
            symbol
            for symbol, weight in weights.items()
            if weight > 1e-12 and daily_returns.get(symbol) is None
        ]
        if missing_held:
            raise BacktestError(
                f"held assets have no close-to-close return on {current_date}: {missing_held}"
            )
        gross_return = sum(
            weight * float(daily_returns.get(symbol) or 0.0) for symbol, weight in weights.items()
        )
        denominator = 1.0 + gross_return
        if denominator <= 0:
            raise BacktestError(f"portfolio lost all capital on {current_date}")
        drifted = {
            symbol: weight * (1.0 + float(daily_returns.get(symbol) or 0.0)) / denominator
            for symbol, weight in weights.items()
            if weight > 1e-15
        }
        drifted_cash = cash_weight / denominator
        rebalance = current_date in target_by_date
        turnover = 0.0
        decision_date: date | None = None
        target = drifted
        target_cash = drifted_cash
        if rebalance:
            decision_date, target = target_by_date[current_date]
            target_cash = 1.0 - sum(target.values())
            symbols = sorted(set(all_symbols).union(drifted).union(target))
            asset_change = sum(
                abs(target.get(symbol, 0.0) - drifted.get(symbol, 0.0)) for symbol in symbols
            )
            cash_change = abs(target_cash - drifted_cash)
            turnover = 0.5 * (asset_change + cash_change)
            for symbol in symbols:
                previous_weight = drifted.get(symbol, 0.0)
                target_weight = target.get(symbol, 0.0)
                delta = target_weight - previous_weight
                position_rows.append(
                    {
                        "date": current_date,
                        "decision_date": decision_date,
                        "symbol": symbol,
                        "pre_trade_weight": previous_weight,
                        "target_weight": target_weight,
                        "weight_delta": delta,
                    }
                )
                if abs(delta) > 1e-12:
                    trade_rows.append(
                        {
                            "date": current_date,
                            "decision_date": decision_date,
                            "symbol": symbol,
                            "pre_trade_weight": previous_weight,
                            "target_weight": target_weight,
                            "weight_delta": delta,
                            "asset_turnover_contribution": 0.5 * abs(delta),
                            "asset_cost_contribution": 0.5 * abs(delta) * cost_rate,
                        }
                    )
        transaction_cost = turnover * cost_rate
        net_return = gross_return - transaction_cost
        if net_return <= -1:
            raise BacktestError(f"net portfolio return is invalid on {current_date}")
        equity_value *= 1.0 + net_return
        weights = dict(target)
        cash_weight = target_cash
        equity_rows.append(
            {
                "date": current_date,
                "gross_return": gross_return,
                "turnover": turnover,
                "transaction_cost": transaction_cost,
                "net_return": net_return,
                "equity": equity_value,
                "rebalance": rebalance,
                "decision_date": decision_date,
                "invested_weight_start": 1.0 - drifted_cash,
                "invested_weight_end": 1.0 - cash_weight,
                "active_positions_end": sum(value > 1e-12 for value in weights.values()),
                "missing_held_returns": len(missing_held),
            }
        )

    return PortfolioBacktest(
        equity=pl.DataFrame(equity_rows, strict=False, infer_schema_length=None).sort("date"),
        trades=(
            pl.DataFrame(trade_rows, strict=False, infer_schema_length=None)
            if trade_rows
            else _empty_trades()
        ),
        positions=(
            pl.DataFrame(position_rows, strict=False, infer_schema_length=None)
            if position_rows
            else _empty_positions()
        ),
    )


def _validate_target(target: dict[str, float]) -> None:
    if not target:
        raise BacktestError("rebalance target has no selected positions")
    if any(value < -1e-12 or value > 1.0 + 1e-12 for value in target.values()):
        raise BacktestError("target weights must be long-only and no greater than one")
    if abs(sum(target.values()) - 1.0) > 1e-9:
        raise BacktestError("target weights must sum to one")


def _empty_trades() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            "date": pl.Date,
            "decision_date": pl.Date,
            "symbol": pl.String,
            "pre_trade_weight": pl.Float64,
            "target_weight": pl.Float64,
            "weight_delta": pl.Float64,
            "asset_turnover_contribution": pl.Float64,
            "asset_cost_contribution": pl.Float64,
        }
    )


def _empty_positions() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            "date": pl.Date,
            "decision_date": pl.Date,
            "symbol": pl.String,
            "pre_trade_weight": pl.Float64,
            "target_weight": pl.Float64,
            "weight_delta": pl.Float64,
        }
    )
