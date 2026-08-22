from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from atlas_finance.financial_normalizer import FinancialNormalizationPackage


class ValuationError(ValueError):
    """Raised when scenario assumptions are invalid."""


@dataclass(frozen=True)
class ValuationScenario:
    scenario_id: str
    name: str
    eps_growth_pct: float
    exit_pe: float
    discount_rate_pct: float
    horizon_years: int


@dataclass(frozen=True)
class ScenarioValuation:
    valuation_id: str
    ticker: str
    as_of: str
    scenario_id: str
    scenario_name: str
    input_period: str
    input_eps: float
    eps_growth_pct: float
    exit_pe: float
    discount_rate_pct: float
    horizon_years: int
    future_eps: float
    future_scenario_price: float
    present_value_per_share: float
    formula: str
    input_row_ids: str
    source_ids: str
    evidence_label: str
    confidence: str


@dataclass(frozen=True)
class ValuationPackage:
    model_id: str
    model_version: str
    status: str
    as_of: str
    input_period: str | None
    reason: str | None
    scenarios: tuple[ScenarioValuation, ...]


DEFAULT_SCENARIOS = (
    ValuationScenario("bear", "Bear", -5.0, 14.0, 12.0, 5),
    ValuationScenario("base", "Base", 5.0, 20.0, 10.0, 5),
    ValuationScenario("bull", "Bull", 10.0, 26.0, 9.0, 5),
)


def load_valuation_scenarios(path: Path | None) -> tuple[ValuationScenario, ...]:
    if path is None:
        return DEFAULT_SCENARIOS
    try:
        payload = json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValuationError(f"Cannot read valuation scenarios {path}: {exc}") from exc
    raw_scenarios = payload.get("scenarios") if isinstance(payload, dict) else None
    if not isinstance(raw_scenarios, list) or not raw_scenarios:
        raise ValuationError("Valuation configuration must contain a non-empty scenarios array")
    scenarios: list[ValuationScenario] = []
    for raw in raw_scenarios:
        if not isinstance(raw, dict):
            raise ValuationError("Every valuation scenario must be an object")
        try:
            scenario = ValuationScenario(
                scenario_id=str(raw["scenario_id"]).strip(),
                name=str(raw["name"]).strip(),
                eps_growth_pct=float(raw["eps_growth_pct"]),
                exit_pe=float(raw["exit_pe"]),
                discount_rate_pct=float(raw["discount_rate_pct"]),
                horizon_years=int(raw["horizon_years"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValuationError(f"Invalid valuation scenario: {raw!r}") from exc
        _validate_scenario(scenario)
        scenarios.append(scenario)
    identifiers = [scenario.scenario_id for scenario in scenarios]
    if len(identifiers) != len(set(identifiers)):
        raise ValuationError("Valuation scenario_id values must be unique")
    return tuple(scenarios)


def build_scenario_valuation(
    package: FinancialNormalizationPackage,
    *,
    ticker: str,
    scenarios: tuple[ValuationScenario, ...] = DEFAULT_SCENARIOS,
) -> ValuationPackage:
    for scenario in scenarios:
        _validate_scenario(scenario)
    annual_eps = sorted(
        (
            row
            for row in package.rows
            if row.line_item_id == "eps_diluted" and row.period_type == "annual"
        ),
        key=lambda row: (row.period_end, row.filed_date),
    )
    if not annual_eps:
        return ValuationPackage(
            model_id="eps-exit-multiple",
            model_version="1.0",
            status="unavailable",
            as_of=package.as_of,
            input_period=None,
            reason="No annual diluted EPS is available at the requested as_of date.",
            scenarios=(),
        )
    input_row = annual_eps[-1]
    if input_row.normalized_value <= 0:
        return ValuationPackage(
            model_id="eps-exit-multiple",
            model_version="1.0",
            status="unavailable",
            as_of=package.as_of,
            input_period=input_row.period_label,
            reason="Latest annual diluted EPS is not positive; this model is not applicable.",
            scenarios=(),
        )
    results: list[ScenarioValuation] = []
    for scenario in scenarios:
        growth = scenario.eps_growth_pct / 100.0
        discount = scenario.discount_rate_pct / 100.0
        future_eps = input_row.normalized_value * (1.0 + growth) ** scenario.horizon_years
        future_price = future_eps * scenario.exit_pe
        present_value = future_price / (1.0 + discount) ** scenario.horizon_years
        values = (future_eps, future_price, present_value)
        if not all(math.isfinite(value) for value in values):
            raise ValuationError(f"Scenario {scenario.scenario_id!r} produced a non-finite value")
        valuation_id = _stable_id(
            ticker,
            package.as_of,
            input_row.row_id,
            *asdict(scenario).values(),
        )
        results.append(
            ScenarioValuation(
                valuation_id=valuation_id,
                ticker=ticker,
                as_of=package.as_of,
                scenario_id=scenario.scenario_id,
                scenario_name=scenario.name,
                input_period=input_row.period_label,
                input_eps=input_row.normalized_value,
                eps_growth_pct=scenario.eps_growth_pct,
                exit_pe=scenario.exit_pe,
                discount_rate_pct=scenario.discount_rate_pct,
                horizon_years=scenario.horizon_years,
                future_eps=future_eps,
                future_scenario_price=future_price,
                present_value_per_share=present_value,
                formula="eps * (1 + growth)^years * exit_pe / (1 + discount_rate)^years",
                input_row_ids=input_row.row_id,
                source_ids=input_row.source_id,
                evidence_label="derived_scenario",
                confidence="exploratory_not_target_price",
            )
        )
    return ValuationPackage(
        model_id="eps-exit-multiple",
        model_version="1.0",
        status="ready",
        as_of=package.as_of,
        input_period=input_row.period_label,
        reason=None,
        scenarios=tuple(results),
    )


def _validate_scenario(scenario: ValuationScenario) -> None:
    values = (scenario.eps_growth_pct, scenario.exit_pe, scenario.discount_rate_pct)
    if not scenario.scenario_id or not scenario.name or not all(math.isfinite(v) for v in values):
        raise ValuationError("Scenario identifiers, names and numeric assumptions are required")
    if scenario.eps_growth_pct <= -100:
        raise ValuationError("eps_growth_pct must be greater than -100")
    if scenario.exit_pe <= 0:
        raise ValuationError("exit_pe must be positive")
    if scenario.discount_rate_pct <= -100:
        raise ValuationError("discount_rate_pct must be greater than -100")
    if not 1 <= scenario.horizon_years <= 20:
        raise ValuationError("horizon_years must be between 1 and 20")


def _stable_id(*parts: object) -> str:
    payload = "|".join(str(value) for value in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
