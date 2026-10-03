from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.operator_identity import (
    LocalIdentity,
    OperatorIdentityError,
    operator_identity_status,
    verify_operator,
)

PROMOTION_POLICY = "evidence_first_minimum_pilot_gate_v1"
APPROVAL_POLICY = "human_pilot_review_no_execution_v1"
APPROVAL_CONFIRMATION = "APPROVE MINIMUM PILOT REVIEW"
APPROVAL_DECISIONS = {"approve", "reject"}
APPROVAL_ROLES = {"owner", "risk_officer"}


class PromotionGateError(RuntimeError):
    """Raised when the pilot-promotion gate cannot verify its evidence."""


@dataclass(frozen=True)
class PromotionGateConfig:
    schema_version: int
    policy: str
    minimum_eligible_sessions_per_forecast: int
    minimum_mature_forecasts: int
    minimum_complete_forward_evaluations: int
    minimum_forward_horizon_sessions: int
    minimum_observation_span_calendar_days: int
    required_approval_roles: tuple[str, ...]
    approval_validity_calendar_days: int
    proposed_pilot_notional_usd: float
    broker_adapters_enabled: bool
    live_execution_enabled: bool

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["required_approval_roles"] = list(self.required_approval_roles)
        return payload


@dataclass(frozen=True)
class PromotionGateOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    requirements: tuple[dict[str, object], ...]


def load_promotion_config(path: Path) -> PromotionGateConfig:
    expected = set(PromotionGateConfig.__dataclass_fields__)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != expected:
            raise ValueError("fields do not match the pilot-gate schema")
        roles = payload["required_approval_roles"]
        if not isinstance(roles, list):
            raise TypeError("required approval roles must be an array")
        config = PromotionGateConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            minimum_eligible_sessions_per_forecast=int(
                payload["minimum_eligible_sessions_per_forecast"]
            ),
            minimum_mature_forecasts=int(payload["minimum_mature_forecasts"]),
            minimum_complete_forward_evaluations=int(
                payload["minimum_complete_forward_evaluations"]
            ),
            minimum_forward_horizon_sessions=int(payload["minimum_forward_horizon_sessions"]),
            minimum_observation_span_calendar_days=int(
                payload["minimum_observation_span_calendar_days"]
            ),
            required_approval_roles=tuple(str(role) for role in roles),
            approval_validity_calendar_days=int(payload["approval_validity_calendar_days"]),
            proposed_pilot_notional_usd=float(payload["proposed_pilot_notional_usd"]),
            broker_adapters_enabled=bool(payload["broker_adapters_enabled"]),
            live_execution_enabled=bool(payload["live_execution_enabled"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise PromotionGateError(f"invalid pilot-promotion config {path}: {exc}") from exc
    _validate_config(config)
    return config


def evaluate_pilot_promotion(
    runtime_root: Path,
    *,
    config_path: Path,
    as_of: date,
    reconciliation_run_id: str | None = None,
    control_run_id: str | None = None,
    continuity_run_id: str | None = None,
    quant_run_id: str | None = None,
    now: datetime | None = None,
) -> PromotionGateOutcome:
    runtime_root = runtime_root.resolve()
    observed_at = _utc_now(now)
    config = load_promotion_config(config_path)
    try:
        identity_status = operator_identity_status(runtime_root)
    except OperatorIdentityError as exc:
        raise PromotionGateError(f"operator identity ledger is invalid: {exc}") from exc
    sessions, session_tip = _read_session_ledger(runtime_root / "state" / "paper_sessions.jsonl")
    reconciliation_dir = _select_artifact(
        runtime_root / "artifacts" / "paper_reconciliation",
        prefix="paper-reconcile-",
        run_id=reconciliation_run_id,
    )
    control_dir = _select_artifact(
        runtime_root / "artifacts" / "control_plane",
        prefix="controls-",
        run_id=control_run_id,
    )
    continuity_dir = _select_artifact(
        runtime_root / "artifacts" / "session_continuity",
        prefix="continuity-",
        run_id=continuity_run_id,
    )
    quant_dir = _select_artifact(
        runtime_root / "artifacts" / "quant",
        prefix="quant-",
        run_id=quant_run_id,
    )
    reconciliation = _read_verified_json(reconciliation_dir, "summary.json")
    controls = _read_verified_json(control_dir, "summary.json")
    continuity = _read_verified_json(continuity_dir, "summary.json")
    continuity_required = {
        "blocking_checks_passed",
        "expected_sessions",
        "captured_eligible_sessions",
        "missing_sessions",
        "capture_rate",
        "session_ledger_tip",
        "shadow_ledger_tip",
    }
    if not continuity_required.issubset(continuity):
        raise PromotionGateError("session-continuity evidence is incomplete")
    evaluations = _read_verified_csv(quant_dir, "forward_evaluations.csv")
    if continuity.get("session_ledger_tip") != session_tip or continuity.get(
        "shadow_ledger_tip"
    ) != reconciliation.get("shadow_event_tip"):
        raise PromotionGateError("session-continuity evidence does not match the current ledgers")
    from atlas_finance.control_plane import _read_control_ledger
    from atlas_finance.paper_sessions import effective_paper_sessions
    from atlas_finance.phase4_diagnostics import inspect_position_market
    from atlas_finance.session_continuity import _read_shadow_ledger, inspect_session_continuity

    shadow_events = _read_shadow_ledger(runtime_root / "state/shadow_portfolio.jsonl")
    shadow_tip = shadow_events[-1]["event_hash"] if shadow_events else None
    _read_verified_json(continuity_dir, "config.json")
    current_continuity, _ = inspect_session_continuity(
        runtime_root, config_path=continuity_dir / "config.json", as_of=as_of, now=observed_at
    )
    from atlas_finance.forward_quarantine import ForwardQuarantineError, quarantined_forecasts
    from atlas_finance.paper_lifecycle import (
        PaperLifecycleError,
        excluded_forecast_ids,
        open_forward_records,
    )
    from atlas_finance.quant.forward_validation import read_forward_records

    forward_records = read_forward_records(runtime_root / "state/quant_forward_validation.jsonl")
    try:
        quarantined = quarantined_forecasts(runtime_root, forward_records)
        excluded_forecasts = excluded_forecast_ids(shadow_events) | set(quarantined)
        held_records = open_forward_records(
            forward_records, shadow_events, quarantined=set(quarantined)
        )
    except (ForwardQuarantineError, PaperLifecycleError) as exc:
        raise PromotionGateError(f"cannot trust quarantine or closure evidence: {exc}") from exc
    market = inspect_position_market(
        runtime_root,
        held_records,
        as_of=as_of,
        now=observed_at,
    )
    control_events = _read_control_ledger(runtime_root / "state/control_plane.jsonl")
    evidence_current = (
        continuity.get("shadow_ledger_tip") == reconciliation.get("shadow_event_tip") == shadow_tip
        and continuity.get("as_of")
        == controls.get("as_of")
        == reconciliation.get("source_shadow_as_of")
        == as_of.isoformat()
        and continuity.get("market_fingerprint") == current_continuity["market_fingerprint"]
        and continuity.get("expected_sessions") == current_continuity["expected_sessions"]
        and continuity.get("missing_sessions") == current_continuity["missing_sessions"]
        and controls.get("shadow_event_tip") == shadow_tip
        and controls.get("session_ledger_tip") == session_tip
        and controls.get("market_fingerprint") == current_continuity["market_fingerprint"]
        and controls.get("market_data") == market
        and controls.get("control_events") == len(control_events)
        and controls.get("operator_identity", {}).get("ledger_events")
        == identity_status["ledger_events"]
        and controls.get("source_continuity_run_id") == continuity_dir.name
        and controls.get("source_reconciliation_run_id") == reconciliation_dir.name
    )
    if not evidence_current:
        raise PromotionGateError(
            "operational evidence is stale; regenerate the complete paper cycle"
        )

    eligible = [
        row
        for row in effective_paper_sessions(sessions, shadow_events)
        if row.get("prospective_eligible") is True
        # Retired, expired or quarantined forecasts never count toward promotion.
        and str(row.get("forecast_id")) not in excluded_forecasts
    ]
    counts_by_forecast: dict[str, int] = {}
    for row in eligible:
        forecast_id = str(row["forecast_id"])
        counts_by_forecast[forecast_id] = counts_by_forecast.get(forecast_id, 0) + 1
    mature_forecasts = sorted(
        forecast_id
        for forecast_id, count in counts_by_forecast.items()
        if count >= config.minimum_eligible_sessions_per_forecast
    )
    complete_evaluations = [
        row
        for row in evaluations
        if row.get("status") == "complete"
        and _int(row.get("horizon_sessions")) >= config.minimum_forward_horizon_sessions
        and str(row.get("forecast_id", "")) in mature_forecasts
    ]
    market_dates = sorted(date.fromisoformat(str(row["market_date"])) for row in eligible)
    observation_span = (market_dates[-1] - market_dates[0]).days if market_dates else 0
    evidence_fingerprint = _hash_json(
        {
            "session_tip": session_tip,
            "reconciliation": {
                "shadow_event_tip": reconciliation.get("shadow_event_tip"),
                "blocking_checks_passed": reconciliation.get("blocking_checks_passed"),
                "discrepancies": reconciliation.get("discrepancies"),
            },
            "controls": {
                "as_of": controls.get("as_of"),
                "paper_kill_switch_engaged": controls.get("paper_kill_switch_engaged"),
                "hard_limits_passed": controls.get("hard_limits_passed"),
                "breaches": controls.get("breaches"),
                "active_accounts": controls.get("active_accounts"),
                "aggregate_notional_usd": controls.get("aggregate_notional_usd"),
            },
            "session_continuity": {
                "as_of": continuity.get("as_of"),
                "session_ledger_tip": continuity.get("session_ledger_tip"),
                "shadow_ledger_tip": continuity.get("shadow_ledger_tip"),
                "expected_sessions": continuity.get("expected_sessions"),
                "captured_eligible_sessions": continuity.get("captured_eligible_sessions"),
                "missing_sessions": continuity.get("missing_sessions"),
                "market_data_gap_sessions": continuity.get("market_data_gap_sessions"),
                "capture_rate": continuity.get("capture_rate"),
                "blocking_checks_passed": continuity.get("blocking_checks_passed"),
            },
            "quant_run_id": quant_dir.name,
            "as_of": as_of.isoformat(),
            "operator_identity": {
                "status": identity_status["status"],
                "roles": identity_status["roles"],
                "ledger_events": identity_status["ledger_events"],
            },
            "config": config.to_dict(),
        }
    )
    approvals = _read_approval_ledger(runtime_root / "state" / "pilot_approvals.jsonl")
    effective_approvals = _effective_approvals(
        approvals,
        evidence_fingerprint=evidence_fingerprint,
        required_roles=config.required_approval_roles,
        observed_at=observed_at,
        validity_days=config.approval_validity_calendar_days,
    )
    requirements = [
        _requirement(
            "mature_paper_forecasts",
            len(mature_forecasts) >= config.minimum_mature_forecasts,
            config.minimum_mature_forecasts,
            len(mature_forecasts),
        ),
        _requirement(
            "complete_forward_evaluations",
            len(complete_evaluations) >= config.minimum_complete_forward_evaluations,
            config.minimum_complete_forward_evaluations,
            len(complete_evaluations),
        ),
        _requirement(
            "observation_span_calendar_days",
            observation_span >= config.minimum_observation_span_calendar_days,
            config.minimum_observation_span_calendar_days,
            observation_span,
        ),
        _requirement(
            "independent_reconciliation",
            reconciliation.get("blocking_checks_passed") is True,
            True,
            reconciliation.get("blocking_checks_passed"),
        ),
        _requirement(
            "operational_controls",
            controls.get("paper_operation_permitted") is True
            and controls.get("hard_limits_passed") is True,
            True,
            controls.get("paper_operation_permitted"),
        ),
        _requirement(
            "session_continuity",
            continuity.get("blocking_checks_passed") is True,
            True,
            continuity.get("blocking_checks_passed"),
        ),
        _requirement(
            "operator_roles_ready",
            identity_status["roles_ready_for_pilot_review"] is True,
            True,
            identity_status["roles_ready_for_pilot_review"],
        ),
    ]
    evidence_ready = all(row["passed"] is True for row in requirements)
    approvals_complete = set(effective_approvals) == set(config.required_approval_roles)
    pilot_review_ready = evidence_ready and approvals_complete
    if not evidence_ready:
        status = "collecting_evidence"
    elif not approvals_complete:
        status = "awaiting_human_approvals"
    else:
        status = "review_ready_execution_disabled"
    run_id = f"promotion-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-{evidence_fingerprint[:8]}"
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": status,
        "policy": config.policy,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        "evidence_fingerprint": evidence_fingerprint,
        "shadow_event_tip": reconciliation.get("shadow_event_tip"),
        "session_ledger_tip": session_tip,
        "operator_identity_events": identity_status["ledger_events"],
        "source_control_run_id": control_dir.name,
        "source_continuity_run_id": continuity_dir.name,
        "source_reconciliation_run_id": reconciliation_dir.name,
        "eligible_sessions": len(eligible),
        "mature_forecasts": len(mature_forecasts),
        "mature_forecast_ids": mature_forecasts,
        "complete_forward_evaluations": len(complete_evaluations),
        "observation_span_calendar_days": observation_span,
        "evidence_ready": evidence_ready,
        "required_approval_roles": list(config.required_approval_roles),
        "effective_approval_roles": sorted(effective_approvals),
        "approvals_complete": approvals_complete,
        "operator_roles_ready": identity_status["roles_ready_for_pilot_review"],
        "session_continuity_passed": continuity["blocking_checks_passed"],
        "expected_paper_sessions": continuity["expected_sessions"],
        "missing_paper_sessions": continuity["missing_sessions"],
        "paper_session_capture_rate": continuity["capture_rate"],
        "pilot_review_ready": pilot_review_ready,
        "proposed_pilot_notional_usd": config.proposed_pilot_notional_usd,
        "automatic_promotion": False,
        "pilot_authorized": False,
        "separate_execution_task_required": True,
        "broker_adapters_enabled": False,
        "live_execution_enabled": False,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    artifact_dir = runtime_root / "artifacts" / "promotion_gate" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "requirements.json", requirements)
    _write_json(artifact_dir / "effective_approvals.json", effective_approvals)
    _write_json(artifact_dir / "operator_identity.json", identity_status)
    _write_json(artifact_dir / "session_continuity.json", continuity)
    _write_json(artifact_dir / "config.json", config.to_dict())
    audit = {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": pilot_review_ready,
        "checks": [
            _check("sustained_evidence", evidence_ready),
            _check(
                "session_continuity",
                continuity["blocking_checks_passed"] is True,
            ),
            _check("distinct_human_approvals", approvals_complete),
            _check("automatic_promotion_disabled", True),
            _check("broker_adapters_disabled", not config.broker_adapters_enabled),
            _check("live_execution_disabled", not config.live_execution_enabled),
            _check("orders_absent", True),
        ],
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "audit.json", audit)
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
    return PromotionGateOutcome(run_id, artifact_dir, summary, tuple(requirements))


def record_pilot_approval(
    runtime_root: Path,
    *,
    evidence_fingerprint: str,
    actor_id: str,
    actor_role: str,
    decision: str,
    reason: str,
    confirmation: str | None = None,
    identity: LocalIdentity | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    runtime_root = runtime_root.resolve()
    observed_at = _utc_now(now)
    if len(evidence_fingerprint) != 64:
        raise PromotionGateError("approval requires a full evidence fingerprint")
    if actor_role not in APPROVAL_ROLES or decision not in APPROVAL_DECISIONS:
        raise PromotionGateError("approval role or decision is invalid")
    if not actor_id.strip() or len(reason.strip()) < 8:
        raise PromotionGateError("approval needs an actor label and a meaningful reason")
    if decision == "approve" and confirmation != APPROVAL_CONFIRMATION:
        raise PromotionGateError("pilot review approval was not explicitly confirmed")
    try:
        identity_verification = verify_operator(
            runtime_root,
            actor_id=actor_id,
            actor_role=actor_role,
            identity=identity,
        )
    except OperatorIdentityError as exc:
        raise PromotionGateError(f"OS-bound operator identity rejected: {exc}") from exc
    events = _read_approval_ledger(runtime_root / "state" / "pilot_approvals.jsonl")
    identity = {
        "evidence_fingerprint": evidence_fingerprint,
        "actor_id": actor_id.strip(),
        "actor_role": actor_role,
        "decision": decision,
        "reason": reason.strip(),
        "occurred_at": observed_at.isoformat(),
        "operator_subject_fingerprint": identity_verification["subject_fingerprint"],
        "identity_assurance": identity_verification["assurance"],
        "identity_verified": True,
    }
    event: dict[str, object] = {
        "schema_version": 1,
        "sequence": len(events) + 1,
        "event_id": f"pilot-review-{_hash_json(identity)[:16]}",
        **identity,
        "previous_event_hash": str(events[-1]["event_hash"]) if events else None,
        "policy": APPROVAL_POLICY,
        "automatic_promotion": False,
        "pilot_authorized": False,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "live_trading": False,
    }
    event["event_hash"] = _event_hash(event)
    _append_approval(runtime_root / "state" / "pilot_approvals.jsonl", events, event)
    return event


def _validate_config(config: PromotionGateConfig) -> None:
    if config.schema_version != 1 or config.policy != PROMOTION_POLICY:
        raise PromotionGateError("pilot-gate schema or policy is invalid")
    if not 1 <= config.minimum_eligible_sessions_per_forecast <= 756:
        raise PromotionGateError("minimum eligible sessions is outside the safe range")
    if not 1 <= config.minimum_mature_forecasts <= 100:
        raise PromotionGateError("minimum mature forecasts is outside the safe range")
    if not 1 <= config.minimum_complete_forward_evaluations <= 500:
        raise PromotionGateError("minimum complete evaluations is outside the safe range")
    if not 5 <= config.minimum_forward_horizon_sessions <= 504:
        raise PromotionGateError("minimum forward horizon is outside the safe range")
    if not 0 <= config.minimum_observation_span_calendar_days <= 1000:
        raise PromotionGateError("minimum observation span is outside the safe range")
    if set(config.required_approval_roles) != APPROVAL_ROLES or len(
        config.required_approval_roles
    ) != len(APPROVAL_ROLES):
        raise PromotionGateError("owner and risk-officer approvals are both required")
    if not 1 <= config.approval_validity_calendar_days <= 30:
        raise PromotionGateError("approval validity is outside the safe range")
    if not 1 <= config.proposed_pilot_notional_usd <= 100:
        raise PromotionGateError("proposed pilot notional must remain at minimum size")
    if config.broker_adapters_enabled or config.live_execution_enabled:
        raise PromotionGateError("broker adapters and live execution must remain disabled")


def _effective_approvals(
    events: list[dict[str, object]],
    *,
    evidence_fingerprint: str,
    required_roles: tuple[str, ...],
    observed_at: datetime,
    validity_days: int,
) -> dict[str, dict[str, object]]:
    latest_by_role: dict[str, dict[str, object]] = {}
    for event in events:
        if event.get("evidence_fingerprint") == evidence_fingerprint:
            latest_by_role[str(event["actor_role"])] = event
    effective: dict[str, dict[str, object]] = {}
    actor_ids: set[str] = set()
    for role in required_roles:
        event = latest_by_role.get(role)
        if event is None or event.get("decision") != "approve":
            continue
        if event.get("identity_verified") is not True:
            continue
        occurred_at = datetime.fromisoformat(str(event["occurred_at"]))
        age = (observed_at.date() - occurred_at.astimezone(UTC).date()).days
        actor_id = str(event["actor_id"])
        subject_fingerprint = str(event.get("operator_subject_fingerprint", ""))
        if (
            not 0 <= age <= validity_days
            or actor_id in actor_ids
            or len(subject_fingerprint) != 64
            or subject_fingerprint in actor_ids
        ):
            continue
        actor_ids.add(actor_id)
        actor_ids.add(subject_fingerprint)
        effective[role] = {
            "event_id": event["event_id"],
            "actor_id": actor_id,
            "actor_role": role,
            "occurred_at": event["occurred_at"],
            "decision": "approve",
            "identity_assurance": event["identity_assurance"],
        }
    return effective


def _read_session_ledger(path: Path) -> tuple[list[dict[str, object]], str | None]:
    if not path.is_file():
        return [], None
    rows: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PromotionGateError("paper-session ledger contains invalid JSON") from exc
        if not isinstance(row, dict):
            raise PromotionGateError("paper-session record is invalid")
        if row.get("sequence") != line_number or row.get("previous_record_hash") != previous_hash:
            raise PromotionGateError("paper-session chain is invalid")
        expected = _hash_json({key: value for key, value in row.items() if key != "record_hash"})
        if row.get("record_hash") != expected:
            raise PromotionGateError("paper-session hash is invalid")
        if row.get("orders_sent") != 0 or row.get("live_trading") is not False:
            raise PromotionGateError("paper-session no-order invariant is violated")
        previous_hash = str(row["record_hash"])
        rows.append(row)
    return rows, previous_hash


def _read_approval_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    events: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PromotionGateError("approval ledger contains invalid JSON") from exc
        if not isinstance(event, dict):
            raise PromotionGateError("approval event is invalid")
        if (
            event.get("sequence") != line_number
            or event.get("previous_event_hash") != previous_hash
        ):
            raise PromotionGateError("approval ledger chain is invalid")
        if event.get("event_hash") != _event_hash(event) or event.get("policy") != APPROVAL_POLICY:
            raise PromotionGateError("approval event integrity is invalid")
        if (
            event.get("pilot_authorized") is not False
            or event.get("orders_sent") != 0
            or event.get("identity_verified") is not True
            or len(str(event.get("operator_subject_fingerprint", ""))) != 64
        ):
            raise PromotionGateError("approval ledger attempted to authorize execution")
        previous_hash = str(event["event_hash"])
        events.append(event)
    return events


def _append_approval(
    path: Path, previous: list[dict[str, object]], event: dict[str, object]
) -> None:
    current = _read_approval_ledger(path)
    current_tip = str(current[-1]["event_hash"]) if current else None
    expected_tip = str(previous[-1]["event_hash"]) if previous else None
    if current_tip != expected_tip:
        raise PromotionGateError("approval ledger changed concurrently")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".jsonl.tmp")
    temporary.write_text(
        "".join(
            json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
            for row in [*current, event]
        ),
        encoding="utf-8",
    )
    temporary.replace(path)
    if _read_approval_ledger(path)[-1]["event_hash"] != event["event_hash"]:
        raise PromotionGateError("approval event verification failed after append")


def _read_verified_json(directory: Path, filename: str) -> dict[str, object]:
    _verify_manifest_file(directory, filename)
    try:
        payload = json.loads((directory / filename).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PromotionGateError(f"cannot read verified artifact {filename}") from exc
    if not isinstance(payload, dict):
        raise PromotionGateError(f"verified artifact root is invalid: {filename}")
    return payload


def _read_verified_csv(directory: Path, filename: str) -> list[dict[str, str]]:
    _verify_manifest_file(directory, filename)
    try:
        with (directory / filename).open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError as exc:
        raise PromotionGateError(f"cannot read verified artifact {filename}") from exc


def _verify_manifest_file(directory: Path, filename: str) -> None:
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PromotionGateError("artifact manifest is unreadable") from exc
    hashes = manifest.get("artifact_sha256") if isinstance(manifest, dict) else None
    if not isinstance(hashes, dict) or filename not in hashes:
        raise PromotionGateError(f"artifact checksum is unavailable: {filename}")
    path = directory / filename
    if not path.is_file() or _file_sha256(path) != hashes[filename]:
        raise PromotionGateError(f"artifact checksum failed: {filename}")


def _select_artifact(root: Path, *, prefix: str, run_id: str | None) -> Path:
    if run_id:
        candidate = root / run_id
        if not candidate.is_dir():
            raise PromotionGateError(f"artifact does not exist: {run_id}")
        return candidate
    candidates = sorted(path for path in root.glob(f"{prefix}*") if path.is_dir())
    if not candidates:
        raise PromotionGateError(f"required evidence is unavailable under {root}")
    return candidates[-1]


def _requirement(
    identifier: str, passed: bool, required: object, actual: object
) -> dict[str, object]:
    return {
        "id": identifier,
        "passed": passed,
        "required": required,
        "actual": actual,
        "blocking": True,
    }


def _check(identifier: str, passed: bool) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "blocking": True}


def _int(value: object) -> int:
    try:
        return int(str(value))
    except ValueError:
        return -1


def _utc_now(value: datetime | None) -> datetime:
    observed = value or datetime.now(UTC)
    if observed.tzinfo is None:
        raise PromotionGateError("now must be timezone-aware")
    return observed.astimezone(UTC)


def _event_hash(event: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in event.items() if key != "event_hash"})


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
