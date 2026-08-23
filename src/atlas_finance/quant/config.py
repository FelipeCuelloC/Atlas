from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


class QuantConfigError(ValueError):
    """Raised when the quantitative contract is inconsistent or unsupported."""


@dataclass(frozen=True)
class FeatureConfig:
    momentum_short_sessions: int
    momentum_long_sessions: int
    volatility_sessions: int
    momentum_short_weight: float
    momentum_long_weight: float
    low_volatility_weight: float


@dataclass(frozen=True)
class PortfolioConfig:
    top_n: int
    min_positions: int
    min_history_sessions: int
    weighting: str
    max_weight: float
    long_only: bool


@dataclass(frozen=True)
class ExecutionConfig:
    rebalance_frequency: str
    execution_lag_sessions: int
    execution_price: str


@dataclass(frozen=True)
class CostConfig:
    commission_bps: float
    slippage_bps: float

    @property
    def total_bps(self) -> float:
        return self.commission_bps + self.slippage_bps


@dataclass(frozen=True)
class ValidationConfig:
    minimum_train_sessions: int
    test_sessions: int
    purge_sessions: int
    embargo_sessions: int
    label_horizon_sessions: int


@dataclass(frozen=True)
class QuantConfig:
    schema_version: int
    name: str
    price_field: str
    universe_policy: str
    features: FeatureConfig
    portfolio: PortfolioConfig
    execution: ExecutionConfig
    costs: CostConfig
    validation: ValidationConfig

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_quant_config(path: Path) -> QuantConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        config = QuantConfig(
            schema_version=int(payload["schema_version"]),
            name=str(payload["name"]),
            price_field=str(payload["price_field"]),
            universe_policy=str(payload["universe_policy"]),
            features=FeatureConfig(**payload["features"]),
            portfolio=PortfolioConfig(**payload["portfolio"]),
            execution=ExecutionConfig(**payload["execution"]),
            costs=CostConfig(**payload["costs"]),
            validation=ValidationConfig(**payload["validation"]),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise QuantConfigError(f"invalid quantitative config {path}: {exc}") from exc
    _validate(config)
    return config


def _validate(config: QuantConfig) -> None:
    if config.schema_version != 1:
        raise QuantConfigError("only quantitative config schema_version 1 is supported")
    if config.price_field != "adjusted_close":
        raise QuantConfigError("the baseline requires adjusted_close")
    feature = config.features
    windows = (
        feature.momentum_short_sessions,
        feature.momentum_long_sessions,
        feature.volatility_sessions,
    )
    if any(window < 2 for window in windows):
        raise QuantConfigError("feature windows must be at least two sessions")
    factor_weight = (
        feature.momentum_short_weight + feature.momentum_long_weight + feature.low_volatility_weight
    )
    if abs(factor_weight - 1.0) > 1e-9:
        raise QuantConfigError("factor weights must sum to one")
    portfolio = config.portfolio
    if not portfolio.long_only:
        raise QuantConfigError("Stage 3 baseline only supports long-only portfolios")
    if portfolio.weighting != "inverse_volatility":
        raise QuantConfigError("only inverse_volatility weighting is supported")
    if not 1 <= portfolio.min_positions <= portfolio.top_n:
        raise QuantConfigError("min_positions must be between one and top_n")
    if not 0 < portfolio.max_weight <= 1:
        raise QuantConfigError("max_weight must be in (0, 1]")
    if portfolio.max_weight * portfolio.top_n < 1.0 - 1e-9:
        raise QuantConfigError("max_weight and top_n cannot form a fully invested portfolio")
    if portfolio.min_history_sessions <= max(windows):
        raise QuantConfigError("min_history_sessions must exceed the longest feature window")
    execution = config.execution
    if execution.rebalance_frequency != "month_end":
        raise QuantConfigError("only month_end rebalancing is supported")
    if execution.execution_lag_sessions < 1:
        raise QuantConfigError("execution_lag_sessions must be at least one")
    if execution.execution_price != "next_session_close":
        raise QuantConfigError("only next_session_close execution is supported")
    if config.costs.commission_bps < 0 or config.costs.slippage_bps < 0:
        raise QuantConfigError("cost assumptions cannot be negative")
    validation = config.validation
    validation_values = (
        validation.minimum_train_sessions,
        validation.test_sessions,
        validation.purge_sessions,
        validation.embargo_sessions,
        validation.label_horizon_sessions,
    )
    if any(value < 0 for value in validation_values):
        raise QuantConfigError("validation session counts cannot be negative")
    if validation.minimum_train_sessions < 2 or validation.test_sessions < 1:
        raise QuantConfigError("validation requires training and test observations")
