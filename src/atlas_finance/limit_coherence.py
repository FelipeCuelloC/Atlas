"""Read-only check that strategy, forward, shadow and control limits cannot contradict."""

from __future__ import annotations

import json
from pathlib import Path


def inspect_limit_coherence(config_root: Path) -> dict[str, object]:
    """A forecast the strategy can produce must be acceptable to every downstream limit."""
    try:
        baseline = _read(config_root / "quant_baseline.json")
        forward = _read(config_root / "quant_forward_validation.json")
        shadow = _read(config_root / "shadow_portfolio.json")
        control = _read(config_root / "controlled_operation.json")
        lifecycle = _read(config_root / "account_lifecycle.json")
        promotion = _read(config_root / "pilot_promotion.json")
        sessions = _read(config_root / "paper_sessions.json")
        values = {
            "strategy_max_weight": float(baseline["portfolio"]["max_weight"]),
            "forward_max_weight": float(forward["maximum_position_weight"]),
            "shadow_max_weight": float(shadow["maximum_position_weight"]),
            "control_max_weight": float(control["maximum_position_weight"]),
            "strategy_min_positions": int(baseline["portfolio"]["min_positions"]),
            "forward_min_positions": int(forward["minimum_positions"]),
            "shadow_min_positions": int(shadow["minimum_positions"]),
            "control_min_positions": int(control["minimum_positions"]),
            "close_after_eligible_sessions": int(lifecycle["close_after_eligible_sessions"]),
            "promotion_min_eligible_sessions": int(
                promotion["minimum_eligible_sessions_per_forecast"]
            ),
            "paper_min_mature_sessions": int(sessions["minimum_mature_sessions"]),
        }
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        return {
            "status": "unavailable",
            "violations": [f"limit configuration cannot be read: {type(exc).__name__}"],
            "values": {},
        }
    violations: list[str] = []
    if not (
        values["strategy_max_weight"]
        <= values["forward_max_weight"]
        <= values["shadow_max_weight"]
        <= values["control_max_weight"]
    ):
        violations.append(
            "position weight caps must satisfy strategy <= forward <= shadow <= control"
        )
    if not (
        values["strategy_min_positions"]
        >= values["forward_min_positions"]
        >= values["shadow_min_positions"]
        >= values["control_min_positions"]
    ):
        violations.append("minimum positions must satisfy strategy >= forward >= shadow >= control")
    if values["close_after_eligible_sessions"] < max(
        values["promotion_min_eligible_sessions"], values["paper_min_mature_sessions"]
    ):
        violations.append("accounts would close before reaching the sessions promotion requires")
    return {
        "status": "incoherent" if violations else "coherent",
        "violations": violations,
        "values": values,
    }


def _read(path: Path) -> dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("configuration root must be an object")
    return payload
