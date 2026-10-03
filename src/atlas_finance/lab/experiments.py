"""The lab's experiment families. Each takes a spec and returns JSON-safe metrics.

Every number is computed from data available at the decision date: signals use prices up to
the close of t, a decision taken at t is executed at the close of t+1 and earns from t+2.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats

from atlas_finance.lab import estimators as est
from atlas_finance.lab.data import Panel, rolling_max, rolling_std, rolling_sum

HISTORY_SESSIONS = 252
RECENT_SESSIONS = 756


@dataclass(frozen=True)
class Spec:
    family: str
    name: str
    params: dict[str, Any]

    @property
    def spec_hash(self) -> str:
        canonical = json.dumps(
            {"family": self.family, "params": self.params}, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class Context:
    """Shared, read-only inputs plus caches so 300 trials do not recompute the same signal."""

    panel: Panel
    universes: dict[str, list[str]]
    cost_bps: float
    stress_cost_bps: float
    weight_cap: float
    model_weights: dict[str, float] = field(default_factory=dict)
    quant_run_id: str | None = None
    quant_oos: dict[str, tuple[list[str], np.ndarray]] = field(default_factory=dict)
    _returns: np.ndarray | None = None
    _signals: dict[str, np.ndarray] = field(default_factory=dict)
    _benchmarks: dict[tuple[str, int, float], np.ndarray] = field(default_factory=dict)

    @property
    def returns(self) -> np.ndarray:
        if self._returns is None:
            self._returns = self.panel.returns()
        return self._returns


SIGNALS = (
    "momentum_21",
    "momentum_63",
    "momentum_126",
    "momentum_252_skip_21",
    "reversal_5",
    "low_volatility_63",
    "low_volatility_252",
    "volatility_trend",
    "near_52w_high",
    "volume_surge",
)


def _lagged_ratio(prices: np.ndarray, lag: int) -> np.ndarray:
    result = np.full(prices.shape, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        result[lag:] = prices[lag:] / prices[:-lag] - 1.0
    return result


def signal(context: Context, name: str) -> np.ndarray:
    """Higher is better. Row t uses nothing after the close of t."""
    if name in context._signals:
        return context._signals[name]
    prices, returns = context.panel.prices, context.returns
    if name.startswith("momentum_") and "skip" not in name:
        values = _lagged_ratio(prices, int(name.split("_")[1]))
    elif name == "momentum_252_skip_21":
        values = np.full(prices.shape, np.nan)
        with np.errstate(divide="ignore", invalid="ignore"):
            values[252:] = prices[231:-21] / prices[:-252] - 1.0
    elif name == "reversal_5":
        values = -_lagged_ratio(prices, 5)
    elif name.startswith("low_volatility_"):
        values = -rolling_std(returns, int(name.split("_")[2]))
    elif name == "volatility_trend":
        with np.errstate(divide="ignore", invalid="ignore"):
            values = -(rolling_std(returns, 21) / rolling_std(returns, 252))
    elif name == "near_52w_high":
        with np.errstate(divide="ignore", invalid="ignore"):
            values = prices / rolling_max(prices, 252)
    elif name == "volume_surge":
        volumes = context.panel.volumes
        with np.errstate(divide="ignore", invalid="ignore"):
            values = (rolling_sum(volumes, 5) / 5.0) / (rolling_sum(volumes, 63) / 63.0)
    else:
        raise ValueError(f"unknown signal: {name}")
    values = np.where(np.isfinite(values), values, np.nan)
    context._signals[name] = values
    return values


def _universe_mask(context: Context, universe: str) -> np.ndarray:
    """dates x symbols: in the universe, priced today and with a full year of history."""
    columns = context.panel.columns(context.universes[universe])
    mask = np.zeros(context.panel.prices.shape, dtype=bool)
    seasoned = np.isfinite(rolling_sum(context.returns, HISTORY_SESSIONS))
    mask[:, columns] = seasoned[:, columns] & np.isfinite(context.panel.prices[:, columns])
    return mask


def _forward_returns(prices: np.ndarray, horizon: int) -> np.ndarray:
    """Return from the close of t+1 to the close of t+1+horizon, stored at t."""
    result = np.full(prices.shape, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        result[: -(horizon + 1)] = prices[horizon + 1 :] / prices[1:-horizon] - 1.0
    return result


def _finite(value: float) -> float | None:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _clean(metrics: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in metrics.items():
        if isinstance(value, (float, np.floating)):
            cleaned[key] = _finite(float(value))
        elif isinstance(value, (np.integer,)):
            cleaned[key] = int(value)
        elif isinstance(value, (np.bool_,)):
            cleaned[key] = bool(value)
        elif isinstance(value, dict):
            cleaned[key] = _clean(value)
        elif isinstance(value, list):
            cleaned[key] = [_clean(item) if isinstance(item, dict) else item for item in value]
        else:
            cleaned[key] = value
    return cleaned


# ---- signal_ic -----------------------------------------------------------------------


def run_signal_ic(spec: Spec, context: Context) -> dict[str, Any]:
    """Does the signal rank next-period returns? (the Alphalens question)"""
    horizon = int(spec.params["horizon"])
    mask = _universe_mask(context, spec.params["universe"])
    values = np.where(mask, signal(context, spec.params["signal"]), np.nan)
    forward = _forward_returns(context.panel.prices, horizon)
    ic = est.rank_information_coefficient(values, forward)
    spread = est.quantile_spread(values, forward)
    lags = max(horizon, est.newey_west_lags(int(np.isfinite(ic).sum()) or 1))
    mean_ic, ic_t = est.mean_t_stat(ic, lags=lags)
    mean_spread, spread_t = est.mean_t_stat(spread, lags=lags)
    valid = ic[np.isfinite(ic)]
    half = valid.size // 2
    return _clean(
        {
            "dates": int(valid.size),
            "mean_ic": mean_ic,
            "ic_t_stat": ic_t,
            "ic_positive_fraction": float((valid > 0).mean()) if valid.size else None,
            "mean_ic_first_half": float(valid[:half].mean()) if half else None,
            "mean_ic_second_half": float(valid[half:].mean()) if half else None,
            "spread_per_period": mean_spread,
            "spread_annualized": mean_spread * est.TRADING_DAYS / horizon,
            "spread_t_stat": spread_t,
        }
    )


# ---- portfolio -----------------------------------------------------------------------


def _target_weights(scheme: str, chosen: np.ndarray, history: np.ndarray, cap: float) -> np.ndarray:
    count = chosen.size
    if scheme == "equal" or history.shape[0] < 60:
        weights = np.full(count, 1.0 / count)
    else:
        covariance, _ = est.ledoit_wolf(history)
        if scheme == "inverse_volatility":
            weights = est.inverse_volatility_weights(covariance)
        elif scheme == "hierarchical_risk_parity":
            weights = est.hierarchical_risk_parity_weights(covariance)
        elif scheme == "minimum_variance":
            weights = est.minimum_variance_weights(covariance)
        else:
            raise ValueError(f"unknown weighting scheme: {scheme}")
    if not np.isfinite(weights).all() or weights.sum() <= 0:
        weights = np.full(count, 1.0 / count)  # a degenerate covariance must not poison the run
    return est.cap_weights(weights, cap)


def backtest(
    context: Context,
    *,
    scores: np.ndarray | None,
    mask: np.ndarray,
    top: int | None,
    scheme: str,
    rebalance: int,
    cost_bps: float,
) -> tuple[np.ndarray, float, int]:
    """Daily net returns, annualized turnover and first live index.

    `scores=None` holds every eligible name (the benchmark). Weights drift between
    rebalances. A held name without a return (delisted or missing bar) earns zero.
    """
    returns = context.returns
    sessions, assets = returns.shape
    start = HISTORY_SESSIONS + 21
    portfolio = np.full(sessions, np.nan)
    weights = np.zeros(assets)
    pending: np.ndarray | None = None
    cost = cost_bps / 10_000.0
    turnover = 0.0
    first_live: int | None = None
    for day in range(start, sessions):
        today = np.nan_to_num(returns[day])
        if weights.any():
            if first_live is None:
                first_live = day
            portfolio[day] = float(weights @ today)
            weights = weights * (1.0 + today)
            total = weights.sum()
            weights = weights / total if total > 0 else weights
        if pending is not None:  # decided yesterday, executed at today's close
            traded = float(np.abs(pending - weights).sum())
            turnover += traded
            if np.isfinite(portfolio[day]):
                portfolio[day] -= traded * cost
            weights, pending = pending, None
        if (day - start) % rebalance == 0:
            eligible = np.flatnonzero(
                mask[day] & (np.isfinite(scores[day]) if scores is not None else True)
            )
            minimum = 2 if top is not None else 1
            if eligible.size >= minimum:
                if scores is None or top is None:
                    chosen = eligible
                else:
                    order = np.argsort(scores[day, eligible])
                    chosen = eligible[order[-min(top, eligible.size) :]]
                history = returns[day - HISTORY_SESSIONS + 1 : day + 1][:, chosen]
                history = history[np.isfinite(history).all(axis=1)]
                target = np.zeros(assets)
                cap = context.weight_cap if top is not None else 1.0
                target[chosen] = _target_weights(scheme, chosen, history, cap)
                pending = target
    live = first_live if first_live is not None else sessions
    years = max((sessions - live) / est.TRADING_DAYS, 1e-9)
    return portfolio, turnover / years, live


def benchmark_returns(
    context: Context, universe: str, rebalance: int, cost_bps: float
) -> np.ndarray:
    """Equal weight in every eligible name of the universe, same schedule and costs."""
    key = (universe, rebalance, cost_bps)
    if key not in context._benchmarks:
        context._benchmarks[key], _, _ = backtest(
            context,
            scores=None,
            mask=_universe_mask(context, universe),
            top=None,
            scheme="equal",
            rebalance=rebalance,
            cost_bps=cost_bps,
        )
    return context._benchmarks[key]


def performance(returns: np.ndarray) -> dict[str, float]:
    values = returns[np.isfinite(returns)]
    if values.size < 2:
        return {"observations": float(values.size)}
    growth = float(np.prod(1.0 + values))
    daily_sharpe = est.sharpe(values)
    return {
        "observations": float(values.size),
        "annual_return": growth ** (est.TRADING_DAYS / values.size) - 1.0,
        "annual_volatility": float(values.std(ddof=1)) * math.sqrt(est.TRADING_DAYS),
        "sharpe_daily": daily_sharpe,
        "sharpe": daily_sharpe * math.sqrt(est.TRADING_DAYS),
        "max_drawdown": est.max_drawdown(values),
        "skewness": float(stats.skew(values)),
        "kurtosis": float(stats.kurtosis(values, fisher=False)),
    }


def relative_metrics(strategy: np.ndarray, benchmark: np.ndarray) -> dict[str, float]:
    """Alpha with HAC errors and how often the strategy beats the benchmark by blocks."""
    both = np.isfinite(strategy) & np.isfinite(benchmark)
    s, b = strategy[both], benchmark[both]
    if s.size < 252:
        return {"common_observations": float(s.size)}
    regression = est.ols_hac(s, b)
    active = s - b
    wins = [
        est.sharpe(s[test]) > est.sharpe(b[test])
        for _, test in est.combinatorial_purged_splits(s.size, groups=10, test_groups=2)
    ]
    return {
        "common_observations": float(s.size),
        "alpha_annual": float(regression.coefficients[0]) * est.TRADING_DAYS,
        "alpha_t_stat": float(regression.t_stats[0]),
        "beta": float(regression.coefficients[1]),
        "benchmark_sharpe": est.sharpe(b) * math.sqrt(est.TRADING_DAYS),
        "benchmark_annual_return": float(np.prod(1.0 + b)) ** (est.TRADING_DAYS / b.size) - 1.0,
        "excess_sharpe": (est.sharpe(s) - est.sharpe(b)) * math.sqrt(est.TRADING_DAYS),
        # Moments of the return over the benchmark: what is deflated for multiple testing.
        "active_sharpe_daily": est.sharpe(active),
        "active_skewness": float(stats.skew(active)),
        "active_kurtosis": float(stats.kurtosis(active, fisher=False)),
        "block_win_fraction": float(np.mean(wins)),
    }


def run_portfolio(spec: Spec, context: Context) -> dict[str, Any]:
    params = spec.params
    mask = _universe_mask(context, params["universe"])
    arguments = {
        "scores": signal(context, params["signal"]),
        "mask": mask,
        "top": int(params["top"]),
        "scheme": params["scheme"],
        "rebalance": int(params["rebalance"]),
    }
    net, turnover, _ = backtest(context, cost_bps=context.cost_bps, **arguments)
    stressed, _, _ = backtest(context, cost_bps=context.stress_cost_bps, **arguments)
    benchmark = benchmark_returns(
        context, params["universe"], arguments["rebalance"], context.cost_bps
    )
    metrics = performance(net)
    metrics["annual_turnover"] = turnover
    metrics["stress_cost_bps"] = context.stress_cost_bps
    metrics["stress_sharpe"] = performance(stressed).get("sharpe", float("nan"))
    stress_relative = relative_metrics(stressed, benchmark)
    metrics["stress_alpha_annual"] = stress_relative.get("alpha_annual", float("nan"))
    metrics.update(relative_metrics(net, benchmark))
    return _clean(metrics)


# ---- refute --------------------------------------------------------------------------


def run_refute(spec: Spec, context: Context) -> dict[str, Any]:
    """Attack one incumbent strategy from the quant tournament with its own OOS returns."""
    strategy = spec.params["strategy_id"]
    if strategy not in context.quant_oos:
        raise ValueError(f"no out-of-sample returns for {strategy}")
    dates, values = context.quant_oos[strategy]
    attack = spec.params["attack"]
    if attack == "subperiods":
        blocks = np.array_split(values, max(1, values.size // int(5 * est.TRADING_DAYS)))
        # A block where the strategy never traded (no fundamentals yet) is not a failure.
        blocks = [block for block in blocks if np.any(block != 0)]
        sharpes = [est.sharpe(block) * math.sqrt(est.TRADING_DAYS) for block in blocks]
        return _clean(
            {
                "blocks": len(sharpes),
                "block_sharpes": [round(value, 3) for value in sharpes],
                "worst_block_sharpe": min(sharpes),
                "positive_block_fraction": float(np.mean([value > 0 for value in sharpes])),
                "refuted": bool(min(sharpes) <= 0),
            }
        )
    if attack == "benchmark_alpha":
        position = {day: index for index, day in enumerate(context.panel.dates)}
        benchmark = benchmark_returns(context, "watchlist", 21, context.cost_bps)
        aligned = np.array(
            [benchmark[position[day]] if day in position else np.nan for day in dates]
        )
        relative = relative_metrics(values, aligned)
        relative["refuted"] = bool(not relative.get("alpha_t_stat", 0.0) > 2.0)
        return _clean(relative)
    if attack == "recent_decay":
        recent = values[-RECENT_SESSIONS:]
        earlier = values[:-RECENT_SESSIONS]
        recent_sharpe = est.sharpe(recent) * math.sqrt(est.TRADING_DAYS)
        earlier_sharpe = est.sharpe(earlier) * math.sqrt(est.TRADING_DAYS)
        return _clean(
            {
                "recent_sessions": int(recent.size),
                "recent_sharpe": recent_sharpe,
                "earlier_sharpe": earlier_sharpe,
                "refuted": bool(recent_sharpe < 0.5 * earlier_sharpe),
            }
        )
    raise ValueError(f"unknown attack: {attack}")


# ---- risk ----------------------------------------------------------------------------


def _recent_block(
    context: Context, symbols: list[str], sessions: int
) -> tuple[list[str], np.ndarray]:
    columns = context.panel.columns(symbols)
    block = context.returns[-sessions:][:, columns]
    usable = np.isfinite(block).all(axis=0)
    names = [context.panel.symbols[column] for column in columns[usable]]
    return names, block[:, usable]


def run_risk(spec: Spec, context: Context) -> dict[str, Any]:
    kind = spec.params["kind"]
    watchlist = context.universes["watchlist"]
    if kind == "garch":
        column = context.panel.columns([spec.params["symbol"]])
        series = context.returns[:, column[0]]
        fit = est.garch11(series[np.isfinite(series)][-2520:])
        fit["volatility_ratio"] = fit["forecast_volatility"] / fit["long_run_volatility"]
        return _clean(fit)
    if kind == "diversification":
        names, block = _recent_block(context, watchlist, HISTORY_SESSIONS)
        covariance, shrinkage = est.ledoit_wolf(block)
        covariance = covariance * est.TRADING_DAYS
        equal = np.full(len(names), 1.0 / len(names))
        result: dict[str, Any] = {
            "window_sessions": HISTORY_SESSIONS,
            "shrinkage": shrinkage,
            "equal_weight": est.diversification(equal, covariance),
        }
        held = [name for name in names if context.model_weights.get(name, 0.0) > 0]
        if held:
            index = [names.index(name) for name in held]
            weights = np.array([context.model_weights[name] for name in held])
            result["model_portfolio"] = est.diversification(
                weights / weights.sum(), covariance[np.ix_(index, index)]
            )
            result["model_holdings"] = held
        return _clean(result)
    if kind == "cointegration_scan":
        columns = context.panel.columns(watchlist)
        prices = np.log(context.panel.prices[-RECENT_SESSIONS:][:, columns])
        names = [context.panel.symbols[column] for column in columns]
        pairs = []
        tested = 0
        for left in range(len(names)):
            for right in range(left + 1, len(names)):
                if not np.isfinite(prices[:, [left, right]]).all():
                    continue
                tested += 1
                test = est.engle_granger(prices[:, left], prices[:, right])
                if test["cointegrated_5pct"]:
                    pairs.append(
                        {
                            "pair": f"{names[left]}/{names[right]}",
                            "adf_t_stat": round(float(test["adf_t_stat"]), 2),
                            "hedge_ratio": round(float(test["hedge_ratio"]), 3),
                            "half_life_sessions": _finite(float(test["half_life_sessions"])),
                        }
                    )
        return _clean(
            {
                "window_sessions": RECENT_SESSIONS,
                "pairs_tested": tested,
                "pairs_passing_5pct": len(pairs),
                "expected_by_chance": round(tested * 0.05, 1),
                "pairs": sorted(pairs, key=lambda item: item["adf_t_stat"])[:10],
            }
        )
    if kind == "market_beta":
        names, block = _recent_block(context, watchlist, RECENT_SESSIONS)
        symbol = spec.params["symbol"]
        if symbol not in names:
            raise ValueError(f"{symbol} lacks a complete recent history")
        market = block.mean(axis=1)
        own = block[:, names.index(symbol)]
        regression = est.ols_hac(own, market)
        path = est.kalman_beta(own, market)
        return _clean(
            {
                "window_sessions": RECENT_SESSIONS,
                "beta": float(regression.coefficients[1]),
                "alpha_annual": float(regression.coefficients[0]) * est.TRADING_DAYS,
                "alpha_t_stat": float(regression.t_stats[0]),
                "r_squared": regression.r_squared,
                "kalman_beta_now": float(path[-1]),
                "kalman_beta_one_year_ago": float(path[-HISTORY_SESSIONS]),
            }
        )
    raise ValueError(f"unknown risk experiment: {kind}")


RUNNERS = {
    "refute": run_refute,
    "risk": run_risk,
    "signal_ic": run_signal_ic,
    "portfolio": run_portfolio,
}


def run(spec: Spec, context: Context) -> dict[str, Any]:
    return RUNNERS[spec.family](spec, context)


def load_quant_oos(run_directory: Path) -> dict[str, tuple[list[str], np.ndarray]]:
    """Out-of-sample daily returns per strategy from a sealed quant run."""
    import polars as pl

    path = run_directory / "oos_returns.csv"
    if not path.is_file():
        return {}
    frame = pl.read_csv(path, try_parse_dates=False).sort("date")
    result = {}
    for strategy in frame.get_column("strategy_id").unique().to_list():
        rows = frame.filter(pl.col("strategy_id") == strategy)
        result[str(strategy)] = (
            [str(day) for day in rows.get_column("date").to_list()],
            rows.get_column("net_return").to_numpy().astype(float),
        )
    return result
