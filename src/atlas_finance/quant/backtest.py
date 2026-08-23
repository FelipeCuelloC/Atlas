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
    exit_events: pl.DataFrame | None = None,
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
    exits_by_date = _exit_events_by_date(exit_events)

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
        scheduled_rebalance = current_date in target_by_date
        forced_events = {
            symbol: event
            for symbol, event in exits_by_date.get(current_date, {}).items()
            if drifted.get(symbol, 0.0) > 1e-12
        }
        rebalance = scheduled_rebalance or bool(forced_events)
        turnover = 0.0
        decision_date: date | None = None
        target = drifted
        target_cash = drifted_cash
        if rebalance:
            if scheduled_rebalance:
                decision_date, target = target_by_date[current_date]
                invalid_targets = sorted(
                    symbol
                    for symbol, event in exits_by_date.get(current_date, {}).items()
                    if target.get(symbol, 0.0) > 1e-12
                )
                if invalid_targets:
                    raise BacktestError(
                        f"scheduled target buys assets on their forced exit date: {invalid_targets}"
                    )
            else:
                decision_date = min(
                    event["previous_trade_date"] for event in forced_events.values()
                )
                target = dict(drifted)
            target = {
                symbol: weight
                for symbol, weight in target.items()
                if symbol not in forced_events
            }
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
                exit_event = forced_events.get(symbol)
                row_decision_date = (
                    exit_event["previous_trade_date"]
                    if exit_event is not None
                    else decision_date
                )
                event_type = (
                    "forced_delisting_exit"
                    if exit_event is not None
                    else "scheduled_rebalance"
                )
                position_rows.append(
                    {
                        "date": current_date,
                        "decision_date": row_decision_date,
                        "symbol": symbol,
                        "pre_trade_weight": previous_weight,
                        "target_weight": target_weight,
                        "weight_delta": delta,
                        "event_type": event_type,
                        "delisting_date": (
                            exit_event["delisting_date"] if exit_event is not None else None
                        ),
                        "exit_source_hash": (
                            exit_event["price_source_hash"]
                            if exit_event is not None
                            else None
                        ),
                    }
                )
                if abs(delta) > 1e-12:
                    trade_rows.append(
                        {
                            "date": current_date,
                            "decision_date": row_decision_date,
                            "symbol": symbol,
                            "pre_trade_weight": previous_weight,
                            "target_weight": target_weight,
                            "weight_delta": delta,
                            "asset_turnover_contribution": 0.5 * abs(delta),
                            "asset_cost_contribution": 0.5 * abs(delta) * cost_rate,
                            "event_type": event_type,
                            "delisting_date": (
                                exit_event["delisting_date"]
                                if exit_event is not None
                                else None
                            ),
                            "exit_source_hash": (
                                exit_event["price_source_hash"]
                                if exit_event is not None
                                else None
                            ),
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


def _exit_events_by_date(
    exit_events: pl.DataFrame | None,
) -> dict[date, dict[str, dict[str, object]]]:
    if exit_events is None or exit_events.is_empty():
        return {}
    required = {
        "symbol",
        "delisting_date",
        "last_trade_date",
        "previous_trade_date",
        "price_source_hash",
        "status",
    }
    missing = sorted(required.difference(exit_events.columns))
    if missing:
        raise BacktestError(f"exit events are missing columns: {missing}")
    complete = exit_events.filter(pl.col("status") == "complete")
    if complete.height != exit_events.height:
        raise BacktestError("all supplied exit events must have status=complete")
    duplicates = complete.group_by(["symbol", "last_trade_date"]).len().filter(
        pl.col("len") > 1
    )
    if not duplicates.is_empty():
        raise BacktestError("exit events contain duplicate symbol-date rows")
    result: dict[date, dict[str, dict[str, object]]] = {}
    for row in complete.iter_rows(named=True):
        if not row["previous_trade_date"] < row["last_trade_date"] <= row["delisting_date"]:
            raise BacktestError(f"exit event dates are invalid for {row['symbol']}")
        result.setdefault(row["last_trade_date"], {})[str(row["symbol"])] = row
    return result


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
            "event_type": pl.String,
            "delisting_date": pl.Date,
            "exit_source_hash": pl.String,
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
            "event_type": pl.String,
            "delisting_date": pl.Date,
            "exit_source_hash": pl.String,
        }
    )
