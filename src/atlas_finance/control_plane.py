from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.operator_identity import (
    LocalIdentity,
    OperatorIdentityError,
    operator_identity_status,
    resolve_local_identity,
    verify_operator,
)

CONTROL_POLICY = "controlled_paper_operation_v1"
CONTROL_ACTIONS = {"engage_paper_kill_switch", "release_paper_kill_switch"}
CONTROL_ROLES = {"researcher", "operations_officer", "risk_officer", "auditor"}
RELEASE_CONFIRMATION = "RELEASE PAPER KILL SWITCH"


class ControlPlaneError(RuntimeError):
    """Raised when Atlas operational controls cannot fail closed."""


@dataclass(frozen=True)
class ControlPlaneConfig:
    schema_version: int
    policy: str
    maximum_notional_per_account_usd: float
    maximum_aggregate_notional_usd: float
    maximum_active_accounts: int
    minimum_positions: int
    maximum_position_weight: float
    maximum_daily_loss_fraction: float
    maximum_drawdown_fraction: float
    maximum_valuation_age_calendar_days: int
    allow_short: bool
    allow_leverage: bool
    broker_adapters_enabled: bool
    live_execution_enabled: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ControlEvaluationOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    breaches: tuple[dict[str, object], ...]


def load_control_config(path: Path) -> ControlPlaneConfig:
    expected = set(ControlPlaneConfig.__dataclass_fields__)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != expected:
            raise ValueError("fields do not match the control-plane schema")
        config = ControlPlaneConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            maximum_notional_per_account_usd=float(payload["maximum_notional_per_account_usd"]),
            maximum_aggregate_notional_usd=float(payload["maximum_aggregate_notional_usd"]),
            maximum_active_accounts=int(payload["maximum_active_accounts"]),
            minimum_positions=int(payload["minimum_positions"]),
            maximum_position_weight=float(payload["maximum_position_weight"]),
            maximum_daily_loss_fraction=float(payload["maximum_daily_loss_fraction"]),
            maximum_drawdown_fraction=float(payload["maximum_drawdown_fraction"]),
            maximum_valuation_age_calendar_days=int(payload["maximum_valuation_age_calendar_days"]),
            allow_short=bool(payload["allow_short"]),
            allow_leverage=bool(payload["allow_leverage"]),
            broker_adapters_enabled=bool(payload["broker_adapters_enabled"]),
            live_execution_enabled=bool(payload["live_execution_enabled"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ControlPlaneError(f"invalid control-plane config {path}: {exc}") from exc
    _validate_config(config)
    return config


def record_kill_switch_action(
    runtime_root: Path,
    *,
    action: str,
    actor_id: str,
    actor_role: str,
    reason: str,
    confirmation: str | None = None,
    identity: LocalIdentity | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    runtime_root = runtime_root.resolve()
    observed_at = _utc_now(now)
    if action not in CONTROL_ACTIONS:
        raise ControlPlaneError(f"unknown control action: {action}")
    if actor_role not in CONTROL_ROLES:
        raise ControlPlaneError(f"unknown control role: {actor_role}")
    if not actor_id.strip() or len(reason.strip()) < 8:
        raise ControlPlaneError("control action needs an actor label and a meaningful reason")
    if action == "release_paper_kill_switch":
        if actor_role != "risk_officer":
            raise ControlPlaneError("only the risk officer can release the paper kill switch")
        if confirmation != RELEASE_CONFIRMATION:
            raise ControlPlaneError("paper kill-switch release was not explicitly confirmed")
        try:
            identity_verification = verify_operator(
                runtime_root,
                actor_id=actor_id,
                actor_role=actor_role,
                identity=identity,
            )
        except OperatorIdentityError as exc:
            raise ControlPlaneError(f"OS-bound risk identity rejected: {exc}") from exc
    else:
        try:
            local_identity = identity or resolve_local_identity()
            identity_verification = {
                "actor_id": actor_id,
                "actor_role": actor_role,
                "subject_fingerprint": local_identity.subject_fingerprint,
                "assurance": local_identity.assurance,
                "verified": "emergency_engage_unrestricted",
            }
        except OperatorIdentityError:
            identity_verification = {
                "actor_id": actor_id,
                "actor_role": actor_role,
                "subject_fingerprint": None,
                "assurance": "unavailable",
                "verified": "emergency_engage_unrestricted",
            }
    events = _read_control_ledger(runtime_root / "state" / "control_plane.jsonl")
    engaged = _kill_switch_engaged(events)
    requested_engaged = action == "engage_paper_kill_switch"
    if engaged == requested_engaged:
        raise ControlPlaneError("requested kill-switch state is already active")
    identity = {
        "action": action,
        "actor_id": actor_id.strip(),
        "actor_role": actor_role,
        "reason": reason.strip(),
        "occurred_at": observed_at.isoformat(),
        "operator_subject_fingerprint": identity_verification["subject_fingerprint"],
        "identity_assurance": identity_verification["assurance"],
        "identity_verification": identity_verification["verified"],
    }
    event: dict[str, object] = {
        "schema_version": 1,
        "sequence": len(events) + 1,
        "event_id": f"control-{_hash_json(identity)[:16]}",
        **identity,
        "paper_kill_switch_engaged": requested_engaged,
        "previous_event_hash": str(events[-1]["event_hash"]) if events else None,
        "policy": CONTROL_POLICY,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "live_trading": False,
    }
    event["event_hash"] = _event_hash(event)
    _append_control_event(runtime_root / "state" / "control_plane.jsonl", events, event)
    return event


def evaluate_operational_controls(
    runtime_root: Path,
    *,
    config_path: Path,
    as_of: date,
    reconciliation_run_id: str | None = None,
    continuity_run_id: str | None = None,
    now: datetime | None = None,
) -> ControlEvaluationOutcome:
    runtime_root = runtime_root.resolve()
    observed_at = _utc_now(now)
    config = load_control_config(config_path)
    try:
        identity_status = operator_identity_status(runtime_root)
    except OperatorIdentityError as exc:
        raise ControlPlaneError(f"operator identity ledger is invalid: {exc}") from exc
    control_events = _read_control_ledger(runtime_root / "state" / "control_plane.jsonl")
    kill_switch_engaged = _kill_switch_engaged(control_events)
    reconciliation_dir = _select_artifact(
        runtime_root / "artifacts" / "paper_reconciliation",
        prefix="paper-reconcile-",
        run_id=reconciliation_run_id,
    )
    reconciliation_summary, accounts = _read_reconciliation(reconciliation_dir)
    continuity_dir = _select_artifact(
        runtime_root / "artifacts" / "session_continuity",
        prefix="continuity-",
        run_id=continuity_run_id,
    )
    continuity_summary = _read_continuity(continuity_dir)
    sessions = _read_paper_sessions(runtime_root / "state" / "paper_sessions.jsonl")
    session_tip = str(sessions[-1]["record_hash"]) if sessions else None
    from atlas_finance.forward_quarantine import ForwardQuarantineError, quarantined_forecasts
    from atlas_finance.paper_lifecycle import PaperLifecycleError, open_forward_records
    from atlas_finance.phase4_diagnostics import inspect_position_market
    from atlas_finance.quant.forward_validation import read_forward_records
    from atlas_finance.session_continuity import _read_shadow_ledger, inspect_session_continuity

    shadow_events = _read_shadow_ledger(runtime_root / "state/shadow_portfolio.jsonl")
    shadow_tip = str(shadow_events[-1]["event_hash"]) if shadow_events else None
    forward_records = read_forward_records(runtime_root / "state/quant_forward_validation.jsonl")
    try:
        held_records = open_forward_records(
            forward_records,
            shadow_events,
            quarantined=set(quarantined_forecasts(runtime_root, forward_records)),
        )
    except (ForwardQuarantineError, PaperLifecycleError) as exc:
        raise ControlPlaneError(f"cannot trust quarantine or closure evidence: {exc}") from exc
    market = inspect_position_market(
        runtime_root,
        held_records,
        as_of=as_of,
        now=observed_at,
    )
    current_continuity, _ = inspect_session_continuity(
        runtime_root,
        config_path=continuity_dir / "config.json",
        as_of=as_of,
        now=observed_at,
    )
    continuity_evidence_current = (
        continuity_summary.get("session_ledger_tip") == session_tip
        and continuity_summary.get("shadow_ledger_tip")
        == reconciliation_summary.get("shadow_event_tip")
        == shadow_tip
        and continuity_summary.get("as_of") == as_of.isoformat()
        and reconciliation_summary.get("source_shadow_as_of") == as_of.isoformat()
        and continuity_summary.get("market_fingerprint") == current_continuity["market_fingerprint"]
        and continuity_summary.get("expected_sessions") == current_continuity["expected_sessions"]
        and continuity_summary.get("missing_sessions") == current_continuity["missing_sessions"]
    )
    breaches: list[dict[str, object]] = []
    if market["status"] != "complete":
        breaches.append(
            _breach(
                "market_coverage_incomplete",
                "held positions lack required close-to-close market coverage",
            )
        )
    if reconciliation_summary.get("blocking_checks_passed") is not True:
        breaches.append(_breach("reconciliation_failed", "independent reconciliation failed"))
    if continuity_summary.get("blocking_checks_passed") is not True:
        breaches.append(
            _breach(
                "session_continuity_gap",
                "prospective paper-session continuity is incomplete",
            )
        )
    if not continuity_evidence_current:
        breaches.append(
            _breach(
                "session_continuity_stale",
                "session-continuity evidence does not match the current ledgers",
            )
        )
    active_accounts = [row for row in accounts if row.get("status") == "active"]
    aggregate_notional = sum(float(row.get("initial_notional_usd", 0)) for row in active_accounts)
    if len(active_accounts) > config.maximum_active_accounts:
        breaches.append(_breach("active_account_limit", "too many active paper accounts"))
    if aggregate_notional > config.maximum_aggregate_notional_usd + 1e-8:
        breaches.append(
            _breach("aggregate_notional_limit", "aggregate paper notional exceeds its limit")
        )
    for account in active_accounts:
        breaches.extend(_account_breaches(account, config=config, as_of=as_of))
    breaches.extend(_session_loss_breaches(sessions, config=config))
    hard_limits_passed = not breaches
    paper_operation_permitted = hard_limits_passed and not kill_switch_engaged
    run_id = (
        f"controls-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-"
        f"{_hash_json([kill_switch_engaged, breaches])[:8]}"
    )
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": "allowed" if paper_operation_permitted else "blocked",
        "policy": config.policy,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        "source_reconciliation_run_id": reconciliation_dir.name,
        "source_continuity_run_id": continuity_dir.name,
        "session_continuity_passed": (
            continuity_summary["blocking_checks_passed"] is True and continuity_evidence_current
        ),
        "session_continuity_evidence_current": continuity_evidence_current,
        "shadow_event_tip": shadow_tip,
        "session_ledger_tip": session_tip,
        "market_fingerprint": current_continuity["market_fingerprint"],
        "market_data": market,
        "expected_paper_sessions": continuity_summary["expected_sessions"],
        "missing_paper_sessions": continuity_summary["missing_sessions"],
        "paper_session_capture_rate": continuity_summary["capture_rate"],
        "paper_kill_switch_engaged": kill_switch_engaged,
        "hard_limits_passed": hard_limits_passed,
        "paper_operation_permitted": paper_operation_permitted,
        "breaches": len(breaches),
        "active_accounts": len(active_accounts),
        "aggregate_notional_usd": aggregate_notional,
        "control_events": len(control_events),
        "permission_model": _permission_model(),
        "operator_identity": identity_status,
        "broker_adapters_enabled": False,
        "live_execution_enabled": False,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    artifact_dir = runtime_root / "artifacts" / "control_plane" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "breaches.json", breaches)
    _write_json(artifact_dir / "config.json", config.to_dict())
    _write_json(artifact_dir / "permissions.json", _permission_model())
    _write_json(artifact_dir / "operator_identity.json", identity_status)
    audit = {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": paper_operation_permitted,
        "checks": [
            _check(
                "independent_reconciliation_passed",
                not any(row["code"] == "reconciliation_failed" for row in breaches),
            ),
            _check(
                "session_continuity_passed",
                continuity_summary["blocking_checks_passed"] is True
                and continuity_evidence_current,
            ),
            _check("hard_limits_passed", hard_limits_passed),
            _check("paper_kill_switch_released", not kill_switch_engaged),
            _check("operator_identity_chain_verified", identity_status["chain_verified"] is True),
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
    return ControlEvaluationOutcome(run_id, artifact_dir, summary, tuple(breaches))


def _validate_config(config: ControlPlaneConfig) -> None:
    if config.schema_version != 1 or config.policy != CONTROL_POLICY:
        raise ControlPlaneError("control-plane schema or policy is invalid")
    if config.maximum_notional_per_account_usd <= 0:
        raise ControlPlaneError("per-account notional limit must be positive")
    if config.maximum_aggregate_notional_usd < config.maximum_notional_per_account_usd:
        raise ControlPlaneError("aggregate notional limit is smaller than the account limit")
    if not 1 <= config.maximum_active_accounts <= 100:
        raise ControlPlaneError("active account limit is outside the safe range")
    if not 2 <= config.minimum_positions <= 100:
        raise ControlPlaneError("minimum positions is outside the safe range")
    if not 0 < config.maximum_position_weight <= 0.5:
        raise ControlPlaneError("maximum position weight is outside the safe range")
    if not 0 < config.maximum_daily_loss_fraction <= 0.1:
        raise ControlPlaneError("daily loss limit is outside the safe range")
    if not 0 < config.maximum_drawdown_fraction <= 0.3:
        raise ControlPlaneError("drawdown limit is outside the safe range")
    if not 0 <= config.maximum_valuation_age_calendar_days <= 10:
        raise ControlPlaneError("valuation age limit is outside the safe range")
    if any(
        (
            config.allow_short,
            config.allow_leverage,
            config.broker_adapters_enabled,
            config.live_execution_enabled,
        )
    ):
        raise ControlPlaneError("risk expansion, broker adapters, and live execution are forbidden")


def _account_breaches(
    account: dict[str, object], *, config: ControlPlaneConfig, as_of: date
) -> list[dict[str, object]]:
    account_id = str(account.get("account_id", "unknown"))
    breaches: list[dict[str, object]] = []
    notional = float(account.get("initial_notional_usd", 0))
    if notional > config.maximum_notional_per_account_usd + 1e-8:
        breaches.append(
            _breach("account_notional_limit", "paper notional exceeds limit", account_id)
        )
    positions = account.get("positions")
    if not isinstance(positions, list) or len(positions) < config.minimum_positions:
        breaches.append(
            _breach("minimum_positions", "paper account is under-diversified", account_id)
        )
        return breaches
    gross = 0.0
    symbols: set[str] = set()
    for position in positions:
        if not isinstance(position, dict):
            breaches.append(_breach("invalid_position", "paper position is invalid", account_id))
            continue
        symbol = str(position.get("symbol", ""))
        units = float(position.get("units", 0))
        weight = float(position.get("target_weight", 0))
        position_notional = float(position.get("gross_notional_usd", 0))
        if not symbol or symbol in symbols:
            breaches.append(
                _breach("duplicate_position", "position identity is invalid", account_id)
            )
        symbols.add(symbol)
        if units < 0 or weight < 0:
            breaches.append(_breach("short_position", "short positions are forbidden", account_id))
        if weight > config.maximum_position_weight + 1e-12:
            breaches.append(
                _breach("position_weight_limit", "position weight exceeds limit", account_id)
            )
        gross += abs(position_notional)
    if gross > notional + 1e-6:
        breaches.append(_breach("leverage_limit", "paper account implies leverage", account_id))
    valuation_date = account.get("valuation_date")
    if not isinstance(valuation_date, str):
        breaches.append(_breach("valuation_missing", "active account has no valuation", account_id))
    else:
        age = (as_of - date.fromisoformat(valuation_date)).days
        if age < 0 or age > config.maximum_valuation_age_calendar_days:
            breaches.append(
                _breach(
                    "valuation_stale",
                    "paper valuation is outside freshness limit",
                    account_id,
                )
            )
    return breaches


def _session_loss_breaches(
    sessions: list[dict[str, object]], *, config: ControlPlaneConfig
) -> list[dict[str, object]]:
    by_account: dict[str, list[dict[str, object]]] = {}
    for session in sessions:
        if session.get("prospective_eligible") is True:
            by_account.setdefault(str(session["account_id"]), []).append(session)
    breaches: list[dict[str, object]] = []
    for account_id, rows in by_account.items():
        ordered = sorted(rows, key=lambda row: str(row["market_date"]))
        peak: float | None = None
        previous: float | None = None
        for row in ordered:
            nav = float(row["nav_usd"])
            if not math.isfinite(nav) or nav <= 0:
                breaches.append(_breach("invalid_nav", "paper NAV is invalid", account_id))
                continue
            if previous and nav / previous - 1 < -config.maximum_daily_loss_fraction:
                breaches.append(
                    _breach("daily_loss_limit", "paper daily loss limit breached", account_id)
                )
            peak = nav if peak is None else max(peak, nav)
            if nav / peak - 1 < -config.maximum_drawdown_fraction:
                breaches.append(
                    _breach("drawdown_limit", "paper drawdown limit breached", account_id)
                )
            previous = nav
    return breaches


def _read_reconciliation(directory: Path) -> tuple[dict[str, object], list[dict[str, object]]]:
    _verify_manifest(directory)
    summary = _read_json(directory / "summary.json")
    accounts = _read_json(directory / "reconstructed_accounts.json")
    if not isinstance(summary, dict) or not isinstance(accounts, list):
        raise ControlPlaneError("reconciliation artifact roots are invalid")
    if not all(isinstance(row, dict) for row in accounts):
        raise ControlPlaneError("reconstructed accounts are invalid")
    return summary, accounts


def _read_continuity(directory: Path) -> dict[str, object]:
    _verify_manifest(directory)
    summary = _read_json(directory / "summary.json")
    if not isinstance(summary, dict):
        raise ControlPlaneError("session-continuity artifact root is invalid")
    required = {
        "blocking_checks_passed",
        "expected_sessions",
        "missing_sessions",
        "capture_rate",
        "session_ledger_tip",
        "shadow_ledger_tip",
    }
    if not required.issubset(summary):
        raise ControlPlaneError("session-continuity artifact is incomplete")
    return summary


def _read_paper_sessions(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    rows: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ControlPlaneError("paper-session ledger contains invalid JSON") from exc
        if not isinstance(row, dict):
            raise ControlPlaneError("paper-session record is invalid")
        if row.get("sequence") != line_number or row.get("previous_record_hash") != previous_hash:
            raise ControlPlaneError("paper-session chain is invalid")
        expected = _hash_json({key: value for key, value in row.items() if key != "record_hash"})
        if row.get("record_hash") != expected:
            raise ControlPlaneError("paper-session hash is invalid")
        if row.get("orders_sent") != 0 or row.get("live_trading") is not False:
            raise ControlPlaneError("paper-session no-order invariant is violated")
        previous_hash = str(row["record_hash"])
        rows.append(row)
    return rows


def _read_control_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    events: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ControlPlaneError("control ledger contains invalid JSON") from exc
        if not isinstance(event, dict):
            raise ControlPlaneError("control event is invalid")
        if (
            event.get("sequence") != line_number
            or event.get("previous_event_hash") != previous_hash
        ):
            raise ControlPlaneError("control ledger chain is invalid")
        if event.get("event_hash") != _event_hash(event) or event.get("policy") != CONTROL_POLICY:
            raise ControlPlaneError("control event integrity is invalid")
        if event.get("orders_sent") != 0 or event.get("live_trading") is not False:
            raise ControlPlaneError("control ledger no-order invariant is violated")
        previous_hash = str(event["event_hash"])
        events.append(event)
    return events


def _append_control_event(
    path: Path, previous: list[dict[str, object]], event: dict[str, object]
) -> None:
    current = _read_control_ledger(path)
    current_tip = str(current[-1]["event_hash"]) if current else None
    expected_tip = str(previous[-1]["event_hash"]) if previous else None
    if current_tip != expected_tip:
        raise ControlPlaneError("control ledger changed concurrently")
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
    if _read_control_ledger(path)[-1]["event_hash"] != event["event_hash"]:
        raise ControlPlaneError("control event verification failed after append")


def _kill_switch_engaged(events: list[dict[str, object]]) -> bool:
    return bool(events[-1]["paper_kill_switch_engaged"]) if events else False


def _permission_model() -> dict[str, object]:
    return {
        "researcher": ["read_evidence", "propose_research", "engage_paper_kill_switch"],
        "operations_officer": ["run_paper_cycle", "engage_paper_kill_switch"],
        "risk_officer": [
            "read_evidence",
            "engage_paper_kill_switch",
            "release_paper_kill_switch_with_explicit_confirmation",
        ],
        "auditor": ["read_evidence", "verify_ledgers"],
        "live_execution": [],
        "enforcement": "OS-bound SID/UID for sensitive release and pilot review",
        "emergency_rule": "engage is unrestricted; release requires OS-bound risk officer",
    }


def _select_artifact(root: Path, *, prefix: str, run_id: str | None) -> Path:
    if run_id:
        candidate = root / run_id
        if not candidate.is_dir():
            raise ControlPlaneError(f"artifact does not exist: {run_id}")
        return candidate
    candidates = sorted(path for path in root.glob(f"{prefix}*") if path.is_dir())
    if not candidates:
        raise ControlPlaneError(f"required control evidence is unavailable under {root}")
    return candidates[-1]


def _verify_manifest(directory: Path) -> None:
    manifest = _read_json(directory / "manifest.json")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("artifact_sha256"), dict):
        raise ControlPlaneError("artifact manifest is invalid")
    for name, expected in manifest["artifact_sha256"].items():
        path = directory / str(name)
        if not path.is_file() or _file_sha256(path) != expected:
            raise ControlPlaneError(f"artifact checksum failed: {name}")


def _breach(code: str, message: str, account_id: str | None = None) -> dict[str, object]:
    return {"code": code, "message": message, "account_id": account_id, "blocking": True}


def _check(identifier: str, passed: bool) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "blocking": True}


def _utc_now(value: datetime | None) -> datetime:
    observed = value or datetime.now(UTC)
    if observed.tzinfo is None:
        raise ControlPlaneError("now must be timezone-aware")
    return observed.astimezone(UTC)


def _event_hash(event: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in event.items() if key != "event_hash"})


def _hash_json(payload: object) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _read_json(path: Path) -> dict[str, object] | list[dict[str, object]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ControlPlaneError(f"cannot read JSON artifact {path}: {exc}") from exc
    if not isinstance(payload, (dict, list)):
        raise ControlPlaneError(f"JSON artifact has invalid root: {path}")
    return payload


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
