from __future__ import annotations

import json
from pathlib import Path

import pytest

from atlas_finance.quant.strategies import StrategyConfigError, load_strategy_registry

PROJECT_ROOT = Path(__file__).parents[1]


def test_versioned_registry_declares_four_research_only_strategies() -> None:
    registry = load_strategy_registry(PROJECT_ROOT / "config" / "quant_strategies.json")

    assert registry.comparison_policy == "research_only_no_automatic_winner"
    assert len(registry.strategies) == 4
    assert {strategy.strategy_id for strategy in registry.strategies} == {
        "factor_momentum_low_volatility",
        "factor_momentum",
        "factor_low_volatility",
        "factor_quality_growth",
    }
    quality = next(
        strategy
        for strategy in registry.strategies
        if strategy.strategy_id == "factor_quality_growth"
    )
    assert quality.requires_fundamentals is True
    assert quality.required_fundamental_fields == (
        "net_margin",
        "operating_margin",
        "return_on_assets",
        "revenue_growth",
    )


def test_registry_rejects_unsupported_or_normalized_weights(tmp_path: Path) -> None:
    payload = json.loads(
        (PROJECT_ROOT / "config" / "quant_strategies.json").read_text(encoding="utf-8")
    )
    payload["strategies"][0]["weights"] = {"future_return_rank": 1.0}
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(StrategyConfigError, match="unsupported"):
        load_strategy_registry(path)

    payload["strategies"][0]["weights"] = {"momentum_short_rank": 0.8}
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(StrategyConfigError, match="sum to one"):
        load_strategy_registry(path)
