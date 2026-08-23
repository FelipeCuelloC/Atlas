from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.storage import Warehouse


class ThesisError(ValueError):
    """Raised when a human-authored thesis edit is invalid."""


@dataclass(frozen=True)
class ThesisEditOutcome:
    ticker: str
    thesis_id: str
    version: int
    hypothesis_id: str
    artifact_dir: Path
    warehouse_path: Path


SUPPORTED_HYPOTHESIS_METRICS = {
    "asset_turnover",
    "eps_growth",
    "free_cash_flow",
    "free_cash_flow_margin",
    "liabilities_to_assets",
    "net_margin",
    "operating_margin",
    "return_on_assets",
    "return_on_equity",
    "revenue_growth",
    "share_count_growth",
}


def add_thesis_hypothesis(
    runtime_root: Path,
    *,
    ticker: str,
    statement: str,
    metric_id: str,
    operator: str,
    threshold: float,
    deadline: date,
    as_of: date,
    confidence_probability: float | None = None,
) -> ThesisEditOutcome:
    normalized_ticker = ticker.strip().upper()
    normalized_statement = " ".join(statement.split())
    if not normalized_statement or len(normalized_statement) > 500:
        raise ThesisError("Hypothesis statement must contain between 1 and 500 characters")
    if metric_id not in SUPPORTED_HYPOTHESIS_METRICS:
        raise ThesisError(f"Unsupported hypothesis metric: {metric_id}")
    if operator not in {">", ">=", "<", "<="}:
        raise ThesisError("Hypothesis operator must be one of >, >=, < or <=")
    if not math.isfinite(threshold):
        raise ThesisError("Hypothesis threshold must be finite")
    if confidence_probability is not None and (
        not math.isfinite(confidence_probability)
        or not 0.01 <= confidence_probability <= 0.99
    ):
        raise ThesisError("Confidence probability must be between 0.01 and 0.99")
    if deadline < as_of:
        raise ThesisError("Hypothesis deadline cannot be before its as_of date")

    runtime_root = runtime_root.resolve()
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    profile = warehouse.load_company(normalized_ticker)
    if profile is None:
        raise ThesisError(f"No stored SEC dossier exists for {normalized_ticker}")
    previous = warehouse.latest_thesis(normalized_ticker)
    if previous is not None and date.fromisoformat(str(previous["as_of"])) > as_of:
        raise ThesisError("Manual thesis edit cannot predate the latest thesis version")
    hypothesis_id = _stable_id(
        normalized_ticker,
        normalized_statement,
        metric_id,
        operator,
        threshold,
        deadline.isoformat(),
    )[:20]
    hypotheses = list(previous.get("hypotheses", [])) if previous else []
    if any(
        isinstance(item, dict) and item.get("hypothesis_id") == hypothesis_id
        for item in hypotheses
    ):
        raise ThesisError("This hypothesis already exists in the latest thesis")
    hypotheses.append(
        {
            "hypothesis_id": hypothesis_id,
            "statement": normalized_statement,
            "metric_id": metric_id,
            "operator": operator,
            "threshold": threshold,
            "deadline": deadline.isoformat(),
            "created_as_of": as_of.isoformat(),
            "confidence_probability": confidence_probability,
            "confidence_source": "human_supplied" if confidence_probability is not None else None,
            "last_evaluated_as_of": None,
            "observed_value": None,
            "observed_units": None,
            "observed_period": None,
            "evidence_ids": [],
            "evaluation": "Awaiting the next source-traceable research run.",
            "status": "open",
        }
    )
    preserved = previous or {}
    thesis = {
        "thesis_id": f"thesis-{normalized_ticker.lower()}",
        "version": int(preserved.get("version", 0)) + 1,
        "ticker": normalized_ticker,
        "company_name": profile.name,
        "as_of": as_of.isoformat(),
        "status": "draft_needs_human_review",
        "thesis_statement": preserved.get("thesis_statement", ""),
        "evidence_for": preserved.get("evidence_for", []),
        "evidence_against": preserved.get("evidence_against", []),
        "falsifiers": preserved.get("falsifiers", []),
        "catalysts": preserved.get("catalysts", []),
        "risks": preserved.get("risks", []),
        "hypotheses": hypotheses,
        "hypothesis_outcomes": _outcome_counts(hypotheses),
        "open_questions": preserved.get("open_questions", []),
        "candidate_fragment_ids": preserved.get("candidate_fragment_ids", []),
        "recommendation": None,
        "position": None,
    }
    created_at = datetime.now(UTC)
    run_id = f"thesis-edit-{normalized_ticker}-{created_at.strftime('%Y%m%dT%H%M%S%fZ')}"
    output_dir = runtime_root / "artifacts" / "theses" / normalized_ticker / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "thesis.json").write_text(
        json.dumps(thesis, indent=2, sort_keys=True), encoding="utf-8"
    )
    warehouse.record_thesis_version(
        thesis=thesis,
        created_at=created_at.isoformat(),
        artifact_dir=str(output_dir.relative_to(runtime_root)),
        research_run_id=run_id,
    )
    return ThesisEditOutcome(
        ticker=normalized_ticker,
        thesis_id=str(thesis["thesis_id"]),
        version=int(thesis["version"]),
        hypothesis_id=hypothesis_id,
        artifact_dir=output_dir,
        warehouse_path=warehouse_path,
    )


def _outcome_counts(hypotheses: list[object]) -> dict[str, int]:
    counts = {status: 0 for status in ("open", "met", "not_met", "needs_definition")}
    for item in hypotheses:
        status = (
            str(item.get("status", "needs_definition"))
            if isinstance(item, dict)
            else "needs_definition"
        )
        counts[status if status in counts else "needs_definition"] += 1
    return counts


def _stable_id(*parts: object) -> str:
    payload = "|".join(str(value) for value in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
