from __future__ import annotations

from collections.abc import Iterable
from datetime import date

import polars as pl

from atlas_finance.quant.config import QuantConfig
from atlas_finance.quant.strategies import StrategySpec

RANK_SOURCE_FIELDS = {
    "momentum_short_rank": "momentum_short",
    "momentum_long_rank": "momentum_long",
    "low_volatility_rank": "volatility",
    "operating_margin_rank": "operating_margin",
    "net_margin_rank": "net_margin",
    "revenue_growth_rank": "revenue_growth",
    "return_on_assets_rank": "return_on_assets",
}
FUNDAMENTAL_VALUE_FIELDS = (
    "operating_margin",
    "net_margin",
    "revenue_growth",
    "return_on_assets",
)
UNIVERSE_LINEAGE_FIELDS = (
    "universe_membership_mode",
    "universe_membership_evidence",
    "universe_valid_from",
    "universe_valid_to",
    "universe_observed_at",
)

DECISION_SCHEMA: dict[str, pl.DataType] = {
    "strategy": pl.String,
    "decision_date": pl.Date,
    "effective_date": pl.Date,
    "return_start_date": pl.Date,
    "symbol": pl.String,
    "momentum_short": pl.Float64,
    "momentum_long": pl.Float64,
    "volatility": pl.Float64,
    "momentum_short_rank": pl.Float64,
    "momentum_long_rank": pl.Float64,
    "low_volatility_rank": pl.Float64,
    "operating_margin": pl.Float64,
    "net_margin": pl.Float64,
    "revenue_growth": pl.Float64,
    "return_on_assets": pl.Float64,
    "operating_margin_rank": pl.Float64,
    "net_margin_rank": pl.Float64,
    "revenue_growth_rank": pl.Float64,
    "return_on_assets_rank": pl.Float64,
    "factor_score": pl.Float64,
    "score_rank": pl.Int64,
    "selected": pl.Boolean,
    "target_weight": pl.Float64,
    "feature_as_of_date": pl.Date,
    "fundamental_period_end": pl.Date,
    "fundamental_filed_date": pl.Date,
    "fundamental_available_date": pl.Date,
    "fundamental_source_hashes": pl.String,
    "universe_membership_mode": pl.String,
    "universe_membership_evidence": pl.String,
    "universe_valid_from": pl.Date,
    "universe_valid_to": pl.Date,
    "universe_observed_at": pl.Date,
}


def build_factor_decisions(features: pl.DataFrame, *, config: QuantConfig) -> pl.DataFrame:
    factor = config.features
    strategy = StrategySpec(
        strategy_id="factor_momentum_low_volatility",
        label="Momentum + low volatility",
        description="Atlas Stage 3 baseline",
        role="candidate",
        weights=(
            ("low_volatility_rank", factor.low_volatility_weight),
            ("momentum_long_rank", factor.momentum_long_weight),
            ("momentum_short_rank", factor.momentum_short_weight),
        ),
    )
    return build_strategy_decisions(features, config=config, strategy=strategy)


def build_strategy_decisions(
    features: pl.DataFrame,
    *,
    config: QuantConfig,
    strategy: StrategySpec,
) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for decision_date, effective_date, return_start_date in _decision_calendar(
        features, execution_lag_sessions=config.execution.execution_lag_sessions
    ):
        candidates = _eligible_candidates(
            features,
            decision_date=decision_date,
            required_through_date=return_start_date,
            config=config,
            strategy=strategy,
        )
        if len(candidates) < config.portfolio.min_positions:
            continue
        ranks: dict[str, dict[str, float]] = {}
        for rank_name, _weight in strategy.weights:
            source_field = RANK_SOURCE_FIELDS[rank_name]
            source_ranks = _percentile_ranks(candidates, source_field)
            ranks[rank_name] = (
                {symbol: 1.0 - rank for symbol, rank in source_ranks.items()}
                if rank_name == "low_volatility_rank"
                else source_ranks
            )
        scores = {
            str(row["symbol"]): sum(
                weight * ranks[rank_name][str(row["symbol"])]
                for rank_name, weight in strategy.weights
            )
            for row in candidates
        }
        ordered = sorted(scores, key=lambda symbol: (-scores[symbol], symbol))
        selected = ordered[: config.portfolio.top_n]
        volatilities = {
            str(row["symbol"]): float(row["volatility"])
            for row in candidates
            if str(row["symbol"]) in selected
        }
        target_weights = _capped_inverse_volatility_weights(
            volatilities, max_weight=config.portfolio.max_weight
        )
        score_ranks = {symbol: index + 1 for index, symbol in enumerate(ordered)}
        for row in sorted(candidates, key=lambda item: str(item["symbol"])):
            symbol = str(row["symbol"])
            rows.append(
                {
                    "strategy": strategy.strategy_id,
                    "decision_date": decision_date,
                    "effective_date": effective_date,
                    "return_start_date": return_start_date,
                    "symbol": symbol,
                    "momentum_short": float(row["momentum_short"]),
                    "momentum_long": float(row["momentum_long"]),
                    "volatility": float(row["volatility"]),
                    "momentum_short_rank": ranks.get("momentum_short_rank", {}).get(symbol),
                    "momentum_long_rank": ranks.get("momentum_long_rank", {}).get(symbol),
                    "low_volatility_rank": ranks.get("low_volatility_rank", {}).get(symbol),
                    **{field: row.get(field) for field in FUNDAMENTAL_VALUE_FIELDS},
                    **{
                        f"{field}_rank": ranks.get(f"{field}_rank", {}).get(symbol)
                        for field in FUNDAMENTAL_VALUE_FIELDS
                    },
                    "factor_score": scores[symbol],
                    "score_rank": score_ranks[symbol],
                    "selected": symbol in target_weights,
                    "target_weight": target_weights.get(symbol, 0.0),
                    "feature_as_of_date": row["feature_as_of_date"],
                    "fundamental_period_end": row.get("fundamental_period_end"),
                    "fundamental_filed_date": row.get("fundamental_filed_date"),
                    "fundamental_available_date": row.get("fundamental_available_date"),
                    "fundamental_source_hashes": row.get("fundamental_source_hashes"),
                    **{field: row.get(field) for field in UNIVERSE_LINEAGE_FIELDS},
                }
            )
    return pl.DataFrame(rows, schema=DECISION_SCHEMA) if rows else _empty_decisions()


def build_equal_weight_decisions(
    features: pl.DataFrame,
    *,
    config: QuantConfig,
    buy_and_hold: bool,
) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    strategy = "equal_weight_buy_hold" if buy_and_hold else "equal_weight_monthly"
    for decision_date, effective_date, return_start_date in _decision_calendar(
        features, execution_lag_sessions=config.execution.execution_lag_sessions
    ):
        candidates = _eligible_candidates(
            features,
            decision_date=decision_date,
            required_through_date=return_start_date,
            config=config,
        )
        if len(candidates) < config.portfolio.min_positions:
            continue
        weight = 1.0 / len(candidates)
        for row in sorted(candidates, key=lambda item: str(item["symbol"])):
            rows.append(
                {
                    "strategy": strategy,
                    "decision_date": decision_date,
                    "effective_date": effective_date,
                    "return_start_date": return_start_date,
                    "symbol": str(row["symbol"]),
                    "momentum_short": float(row["momentum_short"]),
                    "momentum_long": float(row["momentum_long"]),
                    "volatility": float(row["volatility"]),
                    "momentum_short_rank": None,
                    "momentum_long_rank": None,
                    "low_volatility_rank": None,
                    "factor_score": None,
                    "score_rank": None,
                    "selected": True,
                    "target_weight": weight,
                    "feature_as_of_date": row["feature_as_of_date"],
                    **{field: row.get(field) for field in UNIVERSE_LINEAGE_FIELDS},
                }
            )
        if buy_and_hold:
            break
    return pl.DataFrame(rows, schema=DECISION_SCHEMA) if rows else _empty_decisions()


def _decision_calendar(
    features: pl.DataFrame, *, execution_lag_sessions: int
) -> list[tuple[date, date, date]]:
    calendar = sorted(set(features["date"].to_list()))
    month_ends: list[date] = []
    for index, value in enumerate(calendar):
        is_last = index == len(calendar) - 1
        if is_last or (calendar[index + 1].year, calendar[index + 1].month) != (
            value.year,
            value.month,
        ):
            month_ends.append(value)
    index_by_date = {value: index for index, value in enumerate(calendar)}
    result: list[tuple[date, date, date]] = []
    for decision_date in month_ends:
        effective_index = index_by_date[decision_date] + execution_lag_sessions
        return_start_index = effective_index + 1
        if return_start_index >= len(calendar):
            continue
        result.append((decision_date, calendar[effective_index], calendar[return_start_index]))
    return result


def _eligible_candidates(
    features: pl.DataFrame,
    *,
    decision_date: date,
    required_through_date: date | None = None,
    config: QuantConfig,
    strategy: StrategySpec | None = None,
) -> list[dict[str, object]]:
    strategy = strategy or StrategySpec(
        strategy_id="factor_momentum_low_volatility",
        label="baseline",
        description="baseline",
        role="candidate",
        weights=(("momentum_short_rank", 1.0),),
    )
    required_fundamentals = strategy.required_fundamental_fields
    missing = sorted(set(required_fundamentals).difference(features.columns))
    if missing:
        raise ValueError(
            f"strategy {strategy.strategy_id} requires unavailable fundamental fields: {missing}"
        )
    optional_types = {
        **{field: pl.Float64 for field in FUNDAMENTAL_VALUE_FIELDS},
        "fundamental_period_end": pl.Date,
        "fundamental_filed_date": pl.Date,
        "fundamental_available_date": pl.Date,
        "fundamental_source_hashes": pl.String,
        "universe_membership_mode": pl.String,
        "universe_membership_evidence": pl.String,
        "universe_valid_from": pl.Date,
        "universe_valid_to": pl.Date,
        "universe_observed_at": pl.Date,
    }
    enriched = features.with_columns(
        (
            pl.col("universe_eligible")
            if "universe_eligible" in features.columns
            else pl.lit(True)
        ).alias("universe_eligible"),
        *(
            pl.lit(None).cast(dtype).alias(field)
            for field, dtype in optional_types.items()
            if field not in features.columns
        )
    )
    predicate = (
        (pl.col("date") == decision_date)
        & (pl.col("history_sessions") >= config.portfolio.min_history_sessions)
        & pl.col("momentum_short").is_not_null()
        & pl.col("momentum_long").is_not_null()
        & pl.col("volatility").is_not_null()
        & (pl.col("volatility") > 0)
        & pl.col("universe_eligible")
    )
    if required_fundamentals:
        for field in required_fundamentals:
            predicate &= pl.col(field).is_not_null()
        predicate &= (
            pl.col("fundamental_filed_date").is_not_null()
            & pl.col("fundamental_available_date").is_not_null()
            & (pl.col("fundamental_filed_date") < pl.col("date"))
            & (pl.col("fundamental_available_date") <= pl.col("date"))
        )
    if required_through_date is not None and "universe_valid_to" in enriched.columns:
        predicate &= pl.col("universe_valid_to").is_null() | (
            pl.col("universe_valid_to") >= pl.lit(required_through_date)
        )
    eligible = enriched.filter(predicate).select(
        "symbol",
        "momentum_short",
        "momentum_long",
        "volatility",
        "feature_as_of_date",
        *FUNDAMENTAL_VALUE_FIELDS,
        "fundamental_period_end",
        "fundamental_filed_date",
        "fundamental_available_date",
        "fundamental_source_hashes",
        *UNIVERSE_LINEAGE_FIELDS,
    )
    return list(eligible.iter_rows(named=True))


def _percentile_ranks(candidates: Iterable[dict[str, object]], field: str) -> dict[str, float]:
    ordered = sorted(
        ((float(row[field]), str(row["symbol"])) for row in candidates),
        key=lambda item: (item[0], item[1]),
    )
    if len(ordered) == 1:
        return {ordered[0][1]: 0.5}
    denominator = len(ordered) - 1
    ranks: dict[str, float] = {}
    start = 0
    while start < len(ordered):
        end = start + 1
        while end < len(ordered) and ordered[end][0] == ordered[start][0]:
            end += 1
        average_index = (start + end - 1) / 2.0
        for _value, symbol in ordered[start:end]:
            ranks[symbol] = average_index / denominator
        start = end
    return ranks


def _capped_inverse_volatility_weights(
    volatilities: dict[str, float], *, max_weight: float
) -> dict[str, float]:
    if not volatilities:
        return {}
    raw = {symbol: 1.0 / value for symbol, value in volatilities.items() if value > 0}
    if len(raw) != len(volatilities):
        raise ValueError("inverse-volatility weighting requires positive volatility")
    weights: dict[str, float] = {}
    active = set(raw)
    remaining = 1.0
    while active:
        raw_total = sum(raw[symbol] for symbol in active)
        proposed = {symbol: remaining * raw[symbol] / raw_total for symbol in sorted(active)}
        # Exact comparison: downstream paper limits reject any weight above the cap.
        over_cap = [symbol for symbol, value in proposed.items() if value > max_weight]
        if not over_cap:
            weights.update(proposed)
            break
        for symbol in over_cap:
            weights[symbol] = max_weight
            remaining -= max_weight
            active.remove(symbol)
        if remaining < -1e-9:
            raise ValueError("portfolio constraints are infeasible")
    if abs(sum(weights.values()) - 1.0) > 1e-9:
        raise ValueError("portfolio weights do not sum to one")
    return weights


def _empty_decisions() -> pl.DataFrame:
    return pl.DataFrame(schema=DECISION_SCHEMA)
