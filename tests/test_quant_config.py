from __future__ import annotations

import json
from pathlib import Path

import pytest

from atlas_finance.quant.config import QuantConfigError, load_quant_config

PROJECT_ROOT = Path(__file__).parents[1]


def test_baseline_config_has_explicit_safe_execution_contract() -> None:
    config = load_quant_config(PROJECT_ROOT / "config" / "quant_baseline.json")

    assert config.execution.execution_lag_sessions == 1
    assert config.execution.execution_price == "next_session_close"
    assert config.portfolio.long_only is True
    assert config.costs.total_bps == 5.0
    assert config.validation.purge_sessions >= config.validation.label_horizon_sessions


def test_config_rejects_infeasible_position_cap(tmp_path: Path) -> None:
    source = json.loads(
        (PROJECT_ROOT / "config" / "quant_baseline.json").read_text(encoding="utf-8")
    )
    source["portfolio"]["top_n"] = 2
    source["portfolio"]["min_positions"] = 2
    source["portfolio"]["max_weight"] = 0.4
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(source), encoding="utf-8")

    with pytest.raises(QuantConfigError, match="cannot form"):
        load_quant_config(path)
