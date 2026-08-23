from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

MARKET_FACTOR_RANKS = {
    "momentum_short_rank",
    "momentum_long_rank",
    "low_volatility_rank",
}
FUNDAMENTAL_FACTOR_RANKS = {
    "operating_margin_rank",
    "net_margin_rank",
    "revenue_growth_rank",
    "return_on_assets_rank",
}
SUPPORTED_FACTOR_RANKS = MARKET_FACTOR_RANKS | FUNDAMENTAL_FACTOR_RANKS
STRATEGY_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]{2,63}")


class StrategyConfigError(ValueError):
    """Raised when the versioned strategy comparison contract is invalid."""


@dataclass(frozen=True)
class StrategySpec:
    strategy_id: str
    label: str
    description: str
    role: str
    weights: tuple[tuple[str, float], ...]

    @property
    def weight_map(self) -> dict[str, float]:
        return dict(self.weights)

    @property
    def requires_fundamentals(self) -> bool:
        return any(name in FUNDAMENTAL_FACTOR_RANKS for name, _weight in self.weights)

    @property
    def required_fundamental_fields(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                name.removesuffix("_rank")
                for name, _weight in self.weights
                if name in FUNDAMENTAL_FACTOR_RANKS
            )
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "label": self.label,
            "description": self.description,
            "role": self.role,
            "weights": self.weight_map,
            "requires_fundamentals": self.requires_fundamentals,
        }


@dataclass(frozen=True)
class StrategyRegistry:
    schema_version: int
    comparison_policy: str
    strategies: tuple[StrategySpec, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "comparison_policy": self.comparison_policy,
            "strategies": [strategy.to_dict() for strategy in self.strategies],
        }


def load_strategy_registry(path: Path) -> StrategyRegistry:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        strategies = tuple(_strategy_from_payload(row) for row in payload["strategies"])
        registry = StrategyRegistry(
            schema_version=int(payload["schema_version"]),
            comparison_policy=str(payload["comparison_policy"]),
            strategies=strategies,
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise StrategyConfigError(f"invalid strategy registry {path}: {exc}") from exc
    _validate_registry(registry)
    return registry


def _strategy_from_payload(payload: object) -> StrategySpec:
    if not isinstance(payload, dict):
        raise TypeError("each strategy must be an object")
    raw_weights = payload["weights"]
    if not isinstance(raw_weights, dict):
        raise TypeError("strategy weights must be an object")
    weights = tuple(sorted((str(name), float(value)) for name, value in raw_weights.items()))
    return StrategySpec(
        strategy_id=str(payload["strategy_id"]),
        label=str(payload["label"]),
        description=str(payload["description"]),
        role=str(payload["role"]),
        weights=weights,
    )


def _validate_registry(registry: StrategyRegistry) -> None:
    if registry.schema_version != 1:
        raise StrategyConfigError("only strategy registry schema_version 1 is supported")
    if registry.comparison_policy != "research_only_no_automatic_winner":
        raise StrategyConfigError("comparison policy must forbid automatic winner selection")
    if len(registry.strategies) < 3:
        raise StrategyConfigError("the tournament requires at least three candidate strategies")
    identifiers = [strategy.strategy_id for strategy in registry.strategies]
    if len(set(identifiers)) != len(identifiers):
        raise StrategyConfigError("strategy identifiers must be unique")
    for strategy in registry.strategies:
        if not STRATEGY_ID_PATTERN.fullmatch(strategy.strategy_id):
            raise StrategyConfigError(f"invalid strategy identifier: {strategy.strategy_id}")
        if strategy.role != "candidate":
            raise StrategyConfigError("version 1 registry only accepts candidate strategies")
        weights = strategy.weight_map
        unsupported = sorted(set(weights).difference(SUPPORTED_FACTOR_RANKS))
        if unsupported:
            raise StrategyConfigError(f"unsupported factor ranks: {unsupported}")
        if not weights or any(value <= 0 for value in weights.values()):
            raise StrategyConfigError("strategy weights must be positive")
        if abs(sum(weights.values()) - 1.0) > 1e-9:
            raise StrategyConfigError(f"weights for {strategy.strategy_id} must sum to one")
