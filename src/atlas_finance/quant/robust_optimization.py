from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from atlas_finance.quant.config import QuantConfig
from atlas_finance.quant.portfolio import DECISION_SCHEMA

OPTIMIZATION_POLICY = "research_only_walk_forward_no_automatic_selection"


class RobustOptimizationError(ValueError):
    """Raised when robust portfolio assumptions or constraints are infeasible."""


@dataclass(frozen=True)
class RobustOptimizationConfig:
    schema_version: int
    policy: str
    strategy_id: str
    training_sessions: int
    minimum_return_observations: int
    return_shrinkage: float
    covariance_shrinkage: float
    uncertainty_penalty: float
    risk_aversion: float
    turnover_penalty: float
    max_weight: float
    sector_max_weight: float
    max_volatility_ratio_vs_equal_weight: float
    design_aum_usd: float
    participation_limit: float
    iterations: int
    learning_rate: float
    sectors: tuple[tuple[str, str], ...]

    @property
    def sector_by_symbol(self) -> dict[str, str]:
        return dict(self.sectors)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["sectors"] = self.sector_by_symbol
        return payload


@dataclass(frozen=True)
class RobustOptimizationResult:
    decisions: pl.DataFrame
    diagnostics: pl.DataFrame
    payload: dict[str, object]


def load_optimization_config(path: Path) -> RobustOptimizationConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        sectors = tuple(
            sorted(
                (str(symbol).strip().upper(), str(sector).strip())
                for symbol, sector in payload["sectors"].items()
            )
        )
        config = RobustOptimizationConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            strategy_id=str(payload["strategy_id"]),
            training_sessions=int(payload["training_sessions"]),
            minimum_return_observations=int(payload["minimum_return_observations"]),
            return_shrinkage=float(payload["return_shrinkage"]),
            covariance_shrinkage=float(payload["covariance_shrinkage"]),
            uncertainty_penalty=float(payload["uncertainty_penalty"]),
            risk_aversion=float(payload["risk_aversion"]),
            turnover_penalty=float(payload["turnover_penalty"]),
            max_weight=float(payload["max_weight"]),
            sector_max_weight=float(payload["sector_max_weight"]),
            max_volatility_ratio_vs_equal_weight=float(
                payload["max_volatility_ratio_vs_equal_weight"]
            ),
            design_aum_usd=float(payload["design_aum_usd"]),
            participation_limit=float(payload["participation_limit"]),
            iterations=int(payload["iterations"]),
            learning_rate=float(payload["learning_rate"]),
            sectors=sectors,
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RobustOptimizationError(f"invalid optimization config {path}: {exc}") from exc
    _validate_config(config)
    return config


def run_walk_forward_optimization(
    features: pl.DataFrame,
    *,
    quant_config: QuantConfig,
    optimization_config: RobustOptimizationConfig,
) -> RobustOptimizationResult:
    _validate_features(features)
    calendar = _decision_calendar(
        features, execution_lag_sessions=quant_config.execution.execution_lag_sessions
    )
    previous: dict[str, float] = {}
    decision_rows: list[dict[str, object]] = []
    diagnostic_rows: list[dict[str, object]] = []
    for decision_date, effective_date, return_start_date in calendar:
        candidates = _eligible_rows(
            features,
            decision_date=decision_date,
            required_through_date=return_start_date,
            min_history=quant_config.portfolio.min_history_sessions,
        )
        symbols = sorted(str(row["symbol"]) for row in candidates)
        if len(symbols) < quant_config.portfolio.min_positions:
            continue
        missing_sectors = sorted(
            set(symbols).difference(optimization_config.sector_by_symbol)
        )
        if missing_sectors:
            raise RobustOptimizationError(
                f"sector mapping is missing eligible symbols: {missing_sectors}"
            )
        estimates = _estimate_training_distribution(
            features,
            symbols=symbols,
            decision_date=decision_date,
            training_sessions=optimization_config.training_sessions,
            minimum_observations=optimization_config.minimum_return_observations,
            return_shrinkage=optimization_config.return_shrinkage,
            covariance_shrinkage=optimization_config.covariance_shrinkage,
            uncertainty_penalty=optimization_config.uncertainty_penalty,
        )
        usable = estimates["symbols"]
        if len(usable) < quant_config.portfolio.min_positions:
            diagnostic_rows.append(
                _failed_diagnostic(
                    decision_date,
                    "insufficient_training_history",
                    len(usable),
                )
            )
            continue
        candidates_by_symbol = {str(row["symbol"]): row for row in candidates}
        upper_bounds, adv_by_symbol = _liquidity_upper_bounds(
            features,
            symbols=usable,
            decision_date=decision_date,
            config=optimization_config,
        )
        volatilities = {
            symbol: float(candidates_by_symbol[symbol]["volatility"]) for symbol in usable
        }
        volatility_limit = (
            sum(volatilities.values())
            / len(volatilities)
            * optimization_config.max_volatility_ratio_vs_equal_weight
        )
        weights, iterations_used = _optimize_weights(
            symbols=usable,
            means=estimates["means"],
            covariance=estimates["covariance"],
            previous=previous,
            upper_bounds=upper_bounds,
            sectors=optimization_config.sector_by_symbol,
            sector_cap=optimization_config.sector_max_weight,
            volatilities=volatilities,
            volatility_limit=volatility_limit,
            risk_aversion=optimization_config.risk_aversion,
            turnover_penalty=optimization_config.turnover_penalty,
            iterations=optimization_config.iterations,
            learning_rate=optimization_config.learning_rate,
        )
        checks = _constraint_checks(
            weights,
            upper_bounds=upper_bounds,
            sectors=optimization_config.sector_by_symbol,
            sector_cap=optimization_config.sector_max_weight,
            volatilities=volatilities,
            volatility_limit=volatility_limit,
        )
        if not all(checks.values()):
            failed = sorted(key for key, passed in checks.items() if not passed)
            raise RobustOptimizationError(
                f"optimizer produced an infeasible portfolio on {decision_date}: {failed}"
            )
        training_start = estimates["training_start"]
        training_end = estimates["training_end"]
        for symbol in symbols:
            row = candidates_by_symbol[symbol]
            weight = weights.get(symbol, 0.0)
            decision_rows.append(
                _decision_row(
                    row,
                    strategy_id=optimization_config.strategy_id,
                    decision_date=decision_date,
                    effective_date=effective_date,
                    return_start_date=return_start_date,
                    target_weight=weight,
                )
            )
        sector_weights = _sector_weights(weights, optimization_config.sector_by_symbol)
        diagnostic_rows.append(
            {
                "decision_date": decision_date,
                "status": "complete",
                "training_start": training_start,
                "training_end": training_end,
                "training_observations": int(estimates["observations"]),
                "eligible_symbols": len(symbols),
                "optimized_symbols": len(weights),
                "iterations": iterations_used,
                "weight_sum": sum(weights.values()),
                "maximum_weight": max(weights.values()),
                "maximum_sector_weight": max(sector_weights.values()),
                "weighted_volatility": sum(
                    weights[symbol] * volatilities[symbol] for symbol in weights
                ),
                "volatility_limit": volatility_limit,
                "minimum_adv_usd": min(adv_by_symbol.values()),
                "maximum_participation_at_design_aum": max(
                    weights[symbol] * optimization_config.design_aum_usd
                    / adv_by_symbol[symbol]
                    for symbol in weights
                ),
                "constraints_passed": True,
                "reason": None,
                "recommendation": None,
            }
        )
        previous = weights

    decisions = (
        pl.DataFrame(decision_rows, schema=DECISION_SCHEMA)
        if decision_rows
        else pl.DataFrame(schema=DECISION_SCHEMA)
    )
    diagnostics = (
        pl.DataFrame(diagnostic_rows, strict=False, infer_schema_length=None)
        if diagnostic_rows
        else pl.DataFrame()
    )
    complete = (
        diagnostics.filter(pl.col("status") == "complete")
        if not diagnostics.is_empty()
        else diagnostics
    )
    payload: dict[str, object] = {
        "schema_version": 1,
        "status": "complete" if complete.height > 0 else "failed",
        "policy": optimization_config.policy,
        "strategy_id": optimization_config.strategy_id,
        "assumptions": optimization_config.to_dict(),
        "decision_count": complete.height,
        "temporal_rule": "every estimate uses returns strictly before decision_date",
        "constraints": [
            "long_only",
            "asset_cap",
            "sector_cap",
            "liquidity_cap",
            "volatility_exposure",
        ],
        "automatic_selection": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    return RobustOptimizationResult(decisions, diagnostics, payload)


def _estimate_training_distribution(
    features: pl.DataFrame,
    *,
    symbols: list[str],
    decision_date: date,
    training_sessions: int,
    minimum_observations: int,
    return_shrinkage: float,
    covariance_shrinkage: float,
    uncertainty_penalty: float,
) -> dict[str, object]:
    prior = features.filter(
        (pl.col("date") < pl.lit(decision_date))
        & pl.col("symbol").is_in(symbols)
        & pl.col("asset_return").is_not_null()
    )
    calendar = sorted(prior["date"].unique().to_list())[-training_sessions:]
    if not calendar:
        return {"symbols": [], "means": {}, "covariance": {}}
    prior = prior.filter(pl.col("date").is_in(calendar))
    values: dict[str, dict[date, float]] = {}
    for row in prior.select("symbol", "date", "asset_return").iter_rows(named=True):
        values.setdefault(str(row["symbol"]), {})[row["date"]] = float(row["asset_return"])
    usable = sorted(
        symbol for symbol in symbols if len(values.get(symbol, {})) >= minimum_observations
    )
    means: dict[str, float] = {}
    variances: dict[str, float] = {}
    for symbol in usable:
        series = list(values[symbol].values())
        mean = sum(series) / len(series)
        variance = sum((value - mean) ** 2 for value in series) / max(1, len(series) - 1)
        means[symbol] = 252.0 * return_shrinkage * mean
        variances[symbol] = 252.0 * variance
    covariance: dict[tuple[str, str], float] = {}
    average_variance = sum(variances.values()) / len(variances) if variances else 0.0
    for left in usable:
        for right in usable:
            common = sorted(set(values[left]).intersection(values[right]))
            if len(common) < minimum_observations:
                covariance[(left, right)] = 0.0 if left != right else variances[left]
                continue
            left_values = [values[left][value] for value in common]
            right_values = [values[right][value] for value in common]
            left_mean = sum(left_values) / len(left_values)
            right_mean = sum(right_values) / len(right_values)
            sample = 252.0 * sum(
                (lval - left_mean) * (rval - right_mean)
                for lval, rval in zip(left_values, right_values, strict=True)
            ) / max(1, len(common) - 1)
            target = average_variance if left == right else 0.0
            shrunk = (1.0 - covariance_shrinkage) * sample + covariance_shrinkage * target
            if left == right:
                shrunk += uncertainty_penalty * variances[left] / math.sqrt(len(common))
            covariance[(left, right)] = shrunk
    return {
        "symbols": usable,
        "means": means,
        "covariance": covariance,
        "observations": len(calendar),
        "training_start": calendar[0],
        "training_end": calendar[-1],
    }


def _liquidity_upper_bounds(
    features: pl.DataFrame,
    *,
    symbols: list[str],
    decision_date: date,
    config: RobustOptimizationConfig,
) -> tuple[dict[str, float], dict[str, float]]:
    history = features.filter(
        (pl.col("date") <= pl.lit(decision_date)) & pl.col("symbol").is_in(symbols)
    ).sort(["symbol", "date"])
    adv: dict[str, float] = {}
    upper: dict[str, float] = {}
    for symbol in symbols:
        rows = history.filter(pl.col("symbol") == symbol).tail(20)
        if rows.height < 10:
            raise RobustOptimizationError(f"insufficient ADV history for {symbol}")
        daily = (rows["raw_close"] * rows["volume"]).to_list()
        value = sum(float(item) for item in daily) / len(daily)
        if value <= 0:
            raise RobustOptimizationError(f"non-positive ADV for {symbol}")
        adv[symbol] = value
        upper[symbol] = min(
            config.max_weight,
            config.participation_limit * value / config.design_aum_usd,
        )
    if sum(upper.values()) < 1.0 - 1e-9:
        raise RobustOptimizationError("liquidity and asset caps cannot fund a full portfolio")
    return upper, adv


def _optimize_weights(
    *,
    symbols: list[str],
    means: dict[str, float],
    covariance: dict[tuple[str, str], float],
    previous: dict[str, float],
    upper_bounds: dict[str, float],
    sectors: dict[str, str],
    sector_cap: float,
    volatilities: dict[str, float],
    volatility_limit: float,
    risk_aversion: float,
    turnover_penalty: float,
    iterations: int,
    learning_rate: float,
) -> tuple[dict[str, float], int]:
    initial = [previous.get(symbol, 1.0 / len(symbols)) for symbol in symbols]
    weights = _project_constraints(
        initial,
        symbols=symbols,
        upper_bounds=upper_bounds,
        sectors=sectors,
        sector_cap=sector_cap,
        volatilities=volatilities,
        volatility_limit=volatility_limit,
    )
    used = 0
    for iteration in range(1, iterations + 1):
        gradients: list[float] = []
        for left in symbols:
            risk_gradient = 2.0 * sum(
                covariance[(left, right)] * weights[index]
                for index, right in enumerate(symbols)
            )
            gradients.append(
                risk_gradient
                - risk_aversion * means[left]
                + 2.0 * turnover_penalty * (weights[symbols.index(left)] - previous.get(left, 0.0))
            )
        proposal = [
            weight - learning_rate * gradient
            for weight, gradient in zip(weights, gradients, strict=True)
        ]
        projected = _project_constraints(
            proposal,
            symbols=symbols,
            upper_bounds=upper_bounds,
            sectors=sectors,
            sector_cap=sector_cap,
            volatilities=volatilities,
            volatility_limit=volatility_limit,
        )
        used = iteration
        if max(abs(new - old) for new, old in zip(projected, weights, strict=True)) < 1e-10:
            weights = projected
            break
        weights = projected
    return {
        symbol: weight for symbol, weight in zip(symbols, weights, strict=True) if weight > 1e-10
    }, used


def _project_constraints(
    values: list[float],
    *,
    symbols: list[str],
    upper_bounds: dict[str, float],
    sectors: dict[str, str],
    sector_cap: float,
    volatilities: dict[str, float],
    volatility_limit: float,
) -> list[float]:
    weights = _capped_simplex(values, [upper_bounds[symbol] for symbol in symbols])
    for _ in range(50):
        changed = False
        by_sector: dict[str, list[int]] = {}
        for index, symbol in enumerate(symbols):
            by_sector.setdefault(sectors[symbol], []).append(index)
        for indices in by_sector.values():
            total = sum(weights[index] for index in indices)
            if total > sector_cap + 1e-10:
                scale = sector_cap / total
                for index in indices:
                    weights[index] *= scale
                changed = True
        if changed:
            weights = _fill_headroom(
                weights,
                symbols=symbols,
                upper_bounds=upper_bounds,
                sectors=sectors,
                sector_cap=sector_cap,
            )
        exposure = sum(
            weights[index] * volatilities[symbol] for index, symbol in enumerate(symbols)
        )
        if exposure > volatility_limit + 1e-10:
            donors = sorted(
                range(len(symbols)),
                key=lambda index: (-volatilities[symbols[index]], symbols[index]),
            )
            receivers = sorted(
                range(len(symbols)),
                key=lambda index: (volatilities[symbols[index]], symbols[index]),
            )
            moved = False
            for donor in donors:
                for receiver in receivers:
                    gap = volatilities[symbols[donor]] - volatilities[symbols[receiver]]
                    if gap <= 1e-12 or weights[donor] <= 1e-12:
                        continue
                    sector_room = sector_cap - sum(
                        weights[index]
                        for index, symbol in enumerate(symbols)
                        if sectors[symbol] == sectors[symbols[receiver]]
                    )
                    room = min(
                        upper_bounds[symbols[receiver]] - weights[receiver], sector_room
                    )
                    amount = min(weights[donor], room, (exposure - volatility_limit) / gap)
                    if amount > 1e-12:
                        weights[donor] -= amount
                        weights[receiver] += amount
                        moved = True
                        break
                if moved:
                    break
            if not moved:
                raise RobustOptimizationError("volatility exposure constraint is infeasible")
            changed = True
        if not changed:
            break
    if abs(sum(weights) - 1.0) > 1e-8:
        raise RobustOptimizationError("constraint projection does not sum to one")
    return weights


def _capped_simplex(values: list[float], upper: list[float]) -> list[float]:
    if sum(upper) < 1.0 - 1e-12:
        raise RobustOptimizationError("upper bounds cannot fund a full portfolio")
    low = min(value - cap for value, cap in zip(values, upper, strict=True)) - 1.0
    high = max(values) + 1.0
    for _ in range(100):
        midpoint = (low + high) / 2.0
        total = sum(
            min(cap, max(0.0, value - midpoint))
            for value, cap in zip(values, upper, strict=True)
        )
        if total > 1.0:
            low = midpoint
        else:
            high = midpoint
    result = [
        min(cap, max(0.0, value - high))
        for value, cap in zip(values, upper, strict=True)
    ]
    residual = 1.0 - sum(result)
    for index in range(len(result)):
        room = upper[index] - result[index]
        addition = min(room, residual)
        result[index] += addition
        residual -= addition
        if residual <= 1e-12:
            break
    return result


def _fill_headroom(
    weights: list[float],
    *,
    symbols: list[str],
    upper_bounds: dict[str, float],
    sectors: dict[str, str],
    sector_cap: float,
) -> list[float]:
    residual = 1.0 - sum(weights)
    for _ in range(50):
        if residual <= 1e-12:
            break
        candidates: list[tuple[int, float]] = []
        sector_weights = _sector_weights(
            {symbol: weights[index] for index, symbol in enumerate(symbols)}, sectors
        )
        for index, symbol in enumerate(symbols):
            room = min(
                upper_bounds[symbol] - weights[index],
                sector_cap - sector_weights.get(sectors[symbol], 0.0),
            )
            if room > 1e-12:
                candidates.append((index, room))
        if not candidates:
            raise RobustOptimizationError("sector caps cannot fund a full portfolio")
        share = residual / len(candidates)
        moved = 0.0
        for index, room in candidates:
            addition = min(share, room)
            weights[index] += addition
            moved += addition
        if moved <= 1e-12:
            raise RobustOptimizationError("constraint projection has no remaining headroom")
        residual -= moved
    return weights


def _constraint_checks(
    weights: dict[str, float],
    *,
    upper_bounds: dict[str, float],
    sectors: dict[str, str],
    sector_cap: float,
    volatilities: dict[str, float],
    volatility_limit: float,
) -> dict[str, bool]:
    return {
        "fully_invested": abs(sum(weights.values()) - 1.0) <= 1e-8,
        "long_only": all(value >= -1e-12 for value in weights.values()),
        "asset_caps": all(
            value <= upper_bounds[symbol] + 1e-8 for symbol, value in weights.items()
        ),
        "sector_caps": all(
            value <= sector_cap + 1e-8
            for value in _sector_weights(weights, sectors).values()
        ),
        "volatility_exposure": sum(
            weights[symbol] * volatilities[symbol] for symbol in weights
        )
        <= volatility_limit + 1e-8,
    }


def _sector_weights(weights: dict[str, float], sectors: dict[str, str]) -> dict[str, float]:
    result: dict[str, float] = {}
    for symbol, weight in weights.items():
        result[sectors[symbol]] = result.get(sectors[symbol], 0.0) + weight
    return result


def _decision_calendar(
    features: pl.DataFrame, *, execution_lag_sessions: int
) -> list[tuple[date, date, date]]:
    dates = sorted(set(features["date"].to_list()))
    ends = [
        value
        for index, value in enumerate(dates)
        if index == len(dates) - 1
        or (dates[index + 1].year, dates[index + 1].month) != (value.year, value.month)
    ]
    index_by_date = {value: index for index, value in enumerate(dates)}
    result: list[tuple[date, date, date]] = []
    for decision_date in ends:
        effective = index_by_date[decision_date] + execution_lag_sessions
        if effective + 1 < len(dates):
            result.append((decision_date, dates[effective], dates[effective + 1]))
    return result


def _eligible_rows(
    features: pl.DataFrame,
    *,
    decision_date: date,
    required_through_date: date,
    min_history: int,
) -> list[dict[str, object]]:
    predicate = (
        (pl.col("date") == pl.lit(decision_date))
        & (pl.col("history_sessions") >= min_history)
        & pl.col("volatility").is_not_null()
        & (pl.col("volatility") > 0)
    )
    if "universe_eligible" in features.columns:
        predicate &= pl.col("universe_eligible")
    if "universe_valid_to" in features.columns:
        predicate &= pl.col("universe_valid_to").is_null() | (
            pl.col("universe_valid_to") >= pl.lit(required_through_date)
        )
    return list(features.filter(predicate).iter_rows(named=True))


def _decision_row(
    row: dict[str, object],
    *,
    strategy_id: str,
    decision_date: date,
    effective_date: date,
    return_start_date: date,
    target_weight: float,
) -> dict[str, object]:
    payload: dict[str, object] = {field: None for field in DECISION_SCHEMA}
    payload.update(
        {
            "strategy": strategy_id,
            "decision_date": decision_date,
            "effective_date": effective_date,
            "return_start_date": return_start_date,
            "symbol": str(row["symbol"]),
            "momentum_short": row.get("momentum_short"),
            "momentum_long": row.get("momentum_long"),
            "volatility": row.get("volatility"),
            "factor_score": None,
            "score_rank": None,
            "selected": target_weight > 1e-10,
            "target_weight": target_weight,
            "feature_as_of_date": row.get("feature_as_of_date"),
            "fundamental_period_end": row.get("fundamental_period_end"),
            "fundamental_filed_date": row.get("fundamental_filed_date"),
            "fundamental_available_date": row.get("fundamental_available_date"),
            "fundamental_source_hashes": row.get("fundamental_source_hashes"),
            "universe_membership_mode": row.get("universe_membership_mode"),
            "universe_membership_evidence": row.get("universe_membership_evidence"),
            "universe_valid_from": row.get("universe_valid_from"),
            "universe_valid_to": row.get("universe_valid_to"),
            "universe_observed_at": row.get("universe_observed_at"),
        }
    )
    return payload


def _failed_diagnostic(decision_date: date, reason: str, symbols: int) -> dict[str, object]:
    return {
        "decision_date": decision_date,
        "status": "failed",
        "training_start": None,
        "training_end": None,
        "training_observations": 0,
        "eligible_symbols": symbols,
        "optimized_symbols": 0,
        "iterations": 0,
        "weight_sum": None,
        "maximum_weight": None,
        "maximum_sector_weight": None,
        "weighted_volatility": None,
        "volatility_limit": None,
        "minimum_adv_usd": None,
        "maximum_participation_at_design_aum": None,
        "constraints_passed": False,
        "reason": reason,
        "recommendation": None,
    }


def _validate_config(config: RobustOptimizationConfig) -> None:
    if config.schema_version != 1:
        raise RobustOptimizationError("only optimization schema_version 1 is supported")
    if config.policy != OPTIMIZATION_POLICY:
        raise RobustOptimizationError(f"policy must be {OPTIMIZATION_POLICY}")
    if config.training_sessions < 63 or not (
        21 <= config.minimum_return_observations <= config.training_sessions
    ):
        raise RobustOptimizationError("training and minimum observation windows are invalid")
    for name, value in (
        ("return_shrinkage", config.return_shrinkage),
        ("covariance_shrinkage", config.covariance_shrinkage),
    ):
        if not 0 <= value <= 1:
            raise RobustOptimizationError(f"{name} must be in [0, 1]")
    if config.uncertainty_penalty < 0 or config.risk_aversion < 0 or config.turnover_penalty < 0:
        raise RobustOptimizationError("optimizer penalties cannot be negative")
    if not 0 < config.max_weight <= 1 or not 0 < config.sector_max_weight <= 1:
        raise RobustOptimizationError("portfolio caps must be in (0, 1]")
    if config.max_volatility_ratio_vs_equal_weight <= 0:
        raise RobustOptimizationError("volatility exposure ratio must be positive")
    if config.design_aum_usd <= 0 or not 0 < config.participation_limit <= 0.25:
        raise RobustOptimizationError("liquidity assumptions are invalid")
    if config.iterations < 10 or config.learning_rate <= 0:
        raise RobustOptimizationError("optimizer convergence assumptions are invalid")
    if not config.sectors or any(not sector for _, sector in config.sectors):
        raise RobustOptimizationError("sector mapping is required")


def _validate_features(features: pl.DataFrame) -> None:
    required = {
        "date",
        "symbol",
        "asset_return",
        "raw_close",
        "volume",
        "volatility",
        "history_sessions",
        "feature_as_of_date",
    }
    missing = sorted(required.difference(features.columns))
    if missing:
        raise RobustOptimizationError(f"optimization features are missing columns: {missing}")
