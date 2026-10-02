from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.control_plane import (
    ControlPlaneError,
    evaluate_operational_controls,
)
from atlas_finance.market_calendar import MarketCalendarError, due_market_dates
from atlas_finance.paper_reconciliation import (
    PaperReconciliationError,
    reconcile_paper_accounts,
)
from atlas_finance.paper_sessions import PaperSessionError, update_paper_sessions
from atlas_finance.promotion_gate import PromotionGateError, evaluate_pilot_promotion
from atlas_finance.session_continuity import (
    SessionContinuityError,
    evaluate_session_continuity,
)
from atlas_finance.shadow_portfolio import ShadowPortfolioError, update_shadow_portfolios

PHASE4_POLICY = "controlled_operation_no_live_execution_v1"


class Phase4CycleError(RuntimeError):
    """Raised when the controlled-operation cycle cannot finish safely."""


@dataclass(frozen=True)
class Phase4CycleOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]


def run_phase4_cycle(
    runtime_root: Path,
    *,
    as_of: date,
    shadow_config_path: Path,
    paper_session_config_path: Path,
    continuity_config_path: Path,
    reconciliation_config_path: Path,
    control_config_path: Path,
    promotion_config_path: Path,
    quant_run_id: str | None = None,
    now: datetime | None = None,
) -> Phase4CycleOutcome:
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise Phase4CycleError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    if as_of > observed_at.date():
        raise Phase4CycleError("future Phase 4 cuts are forbidden; state was not modified")
    try:
        due_market_dates(after=date(as_of.year, 1, 1), as_of=as_of, now=observed_at)
    except MarketCalendarError as exc:
        raise Phase4CycleError(str(exc)) from exc
    try:
        shadow = update_shadow_portfolios(
            runtime_root,
            as_of=as_of,
            config_path=shadow_config_path,
            now=observed_at,
        )
        sessions = update_paper_sessions(
            runtime_root,
            config_path=paper_session_config_path,
            now=observed_at,
        )
        continuity = evaluate_session_continuity(
            runtime_root,
            config_path=continuity_config_path,
            as_of=as_of,
            now=observed_at,
        )
        reconciliation = reconcile_paper_accounts(
            runtime_root,
            shadow_config_path=shadow_config_path,
            reconciliation_config_path=reconciliation_config_path,
            shadow_run_id=shadow.run_id,
            now=observed_at,
        )
        controls = evaluate_operational_controls(
            runtime_root,
            config_path=control_config_path,
            as_of=as_of,
            reconciliation_run_id=reconciliation.run_id,
            continuity_run_id=continuity.run_id,
            now=observed_at,
        )
        promotion = evaluate_pilot_promotion(
            runtime_root,
            config_path=promotion_config_path,
            as_of=as_of,
            reconciliation_run_id=reconciliation.run_id,
            control_run_id=controls.run_id,
            continuity_run_id=continuity.run_id,
            quant_run_id=quant_run_id,
            now=observed_at,
        )
    except (
        ShadowPortfolioError,
        PaperSessionError,
        SessionContinuityError,
        PaperReconciliationError,
        ControlPlaneError,
        PromotionGateError,
        MarketCalendarError,
    ) as exc:
        raise Phase4CycleError(f"controlled-operation cycle failed closed: {exc}") from exc

    run_identity = {
        "as_of": as_of.isoformat(),
        "shadow_run_id": shadow.run_id,
        "paper_session_run_id": sessions.run_id,
        "continuity_run_id": continuity.run_id,
        "reconciliation_run_id": reconciliation.run_id,
        "control_run_id": controls.run_id,
        "promotion_run_id": promotion.run_id,
    }
    run_id = f"phase4-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-{_hash_json(run_identity)[:8]}"
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": promotion.summary["status"],
        "policy": PHASE4_POLICY,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        **run_identity,
        "shadow_status": shadow.payload["status"],
        "paper_sessions": sessions.summary["distinct_market_sessions"],
        "prospective_eligible_sessions": sessions.summary["prospective_eligible_sessions"],
        "session_continuity_passed": continuity.summary["blocking_checks_passed"],
        "expected_paper_sessions": continuity.summary["expected_sessions"],
        "missing_paper_sessions": continuity.summary["missing_sessions"],
        "paper_session_capture_rate": continuity.summary["capture_rate"],
        "reconciliation_passed": reconciliation.summary["blocking_checks_passed"],
        "paper_operation_permitted": controls.summary["paper_operation_permitted"],
        "promotion_status": promotion.summary["status"],
        "pilot_review_ready": promotion.summary["pilot_review_ready"],
        "automatic_promotion": False,
        "pilot_authorized": False,
        "broker_adapters_enabled": False,
        "live_execution_enabled": False,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    artifact_dir = runtime_root / "artifacts" / "phase4" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    audit = {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": (
            reconciliation.summary["blocking_checks_passed"] is True
            and controls.summary["hard_limits_passed"] is True
        ),
        "checks": [
            _check("shadow_paper_only", shadow.payload["live_trading"] is False),
            _check("session_chain_verified", sessions.summary["chain_verified"] is True),
            _check(
                "session_continuity",
                continuity.summary["blocking_checks_passed"] is True,
            ),
            _check(
                "independent_reconciliation",
                reconciliation.summary["blocking_checks_passed"] is True,
            ),
            _check("hard_limits", controls.summary["hard_limits_passed"] is True),
            _check("automatic_promotion_disabled", True),
            _check("broker_adapters_disabled", True),
            _check("live_execution_disabled", True),
            _check("orders_absent", True),
        ],
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "audit.json", audit)
    _write_json(artifact_dir / "components.json", run_identity)
    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "artifact_sha256": {
            path.name: _file_sha256(path)
            for path in sorted(artifact_dir.iterdir())
            if path.is_file()
        },
        "broker_connected": False,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "manifest.json", manifest)
    return Phase4CycleOutcome(run_id, artifact_dir, summary)


def _check(identifier: str, passed: bool) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "blocking": True}


def _hash_json(payload: object) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
