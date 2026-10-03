"""Owner-signed, append-only quarantine for sealed forecasts that violate paper limits.

The forward ledger is never rewritten. A quarantined forecast stays sealed and visible, never
opens a paper account and never counts toward maturity.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from atlas_finance.ledger_io import append_chained_records
from atlas_finance.operator_identity import (
    LocalIdentity,
    OperatorIdentityError,
    verify_operator,
)

QUARANTINE_POLICY = "forward_quarantine_append_only_v1"
QUARANTINE_CONFIRMATION = "QUARANTINE ATLAS FORECASTS"
QUARANTINE_LEDGER = "forward_quarantine.jsonl"
QUARANTINE_REASON_CODE = "shadow_policy_violation"


class ForwardQuarantineError(RuntimeError):
    """Raised when a quarantine record cannot be trusted or safely appended."""


def read_quarantine_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    events: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ForwardQuarantineError("quarantine ledger contains invalid JSON") from exc
        if not isinstance(event, dict) or not isinstance(event.get("payload"), dict):
            raise ForwardQuarantineError("quarantine event is invalid")
        if (
            event.get("sequence") != line_number
            or event.get("previous_event_hash") != previous_hash
            or event.get("event_hash") != _event_hash(event)
            or event.get("policy") != QUARANTINE_POLICY
            or event.get("event_type") != "forecast_quarantined"
        ):
            raise ForwardQuarantineError("quarantine ledger chain is invalid")
        if (
            event.get("broker_connected") is not False
            or event.get("orders_sent") != 0
            or event.get("live_trading") is not False
            or event.get("recommendation") is not None
        ):
            raise ForwardQuarantineError("quarantine ledger violates safety invariants")
        previous_hash = str(event["event_hash"])
        events.append(event)
    return events


def quarantined_forecasts(
    runtime_root: Path, forward_records: list[dict[str, object]]
) -> dict[str, dict[str, object]]:
    """Return verified quarantine events by forecast id; any mismatch fails closed."""
    events = read_quarantine_ledger(runtime_root.resolve() / "state" / QUARANTINE_LEDGER)
    if not events:
        return {}
    record_by_id = {str(record.get("forecast_id")): record for record in forward_records}
    result: dict[str, dict[str, object]] = {}
    for event in events:
        payload = event["payload"]
        assert isinstance(payload, dict)
        forecast_id = str(payload.get("forecast_id", ""))
        record = record_by_id.get(forecast_id)
        if record is None or record.get("record_hash") != payload.get("forecast_record_hash"):
            raise ForwardQuarantineError(
                "quarantine record does not match a sealed forward forecast"
            )
        if forecast_id in result:
            raise ForwardQuarantineError("a forecast was quarantined more than once")
        result[forecast_id] = event
    return result


def eligible_forward_records(
    runtime_root: Path, forward_records: list[dict[str, object]]
) -> list[dict[str, object]]:
    quarantined = quarantined_forecasts(runtime_root, forward_records)
    return [row for row in forward_records if str(row.get("forecast_id")) not in quarantined]


def quarantine_candidates(
    runtime_root: Path, *, shadow_config_path: Path
) -> list[dict[str, object]]:
    """Sealed forecasts that fail the shadow policy and are not yet quarantined (read-only)."""
    from atlas_finance.quant.forward_validation import ForwardValidationError, read_forward_records
    from atlas_finance.shadow_portfolio import (
        ShadowPortfolioError,
        _load_event_ledger,
        _validate_forecast,
        load_shadow_portfolio_config,
    )

    runtime_root = runtime_root.resolve()
    try:
        config = load_shadow_portfolio_config(shadow_config_path)
        records = read_forward_records(runtime_root / "state" / "quant_forward_validation.jsonl")
        shadow_events = _load_event_ledger(runtime_root / "state" / "shadow_portfolio.jsonl")
    except (ShadowPortfolioError, ForwardValidationError, OSError) as exc:
        raise ForwardQuarantineError(f"cannot trust the quarantine inputs: {exc}") from exc
    already = quarantined_forecasts(runtime_root, records)
    with_account = {str(event["forecast_id"]) for event in shadow_events}
    candidates: list[dict[str, object]] = []
    for record in records:
        forecast_id = str(record["forecast_id"])
        if forecast_id in already:
            continue
        try:
            _validate_forecast(record, config=config)
        except ShadowPortfolioError as exc:
            if forecast_id in with_account:
                raise ForwardQuarantineError(
                    "an invalid forecast already has a paper account; retire the account instead"
                ) from exc
            holdings = record.get("holdings")
            weights = (
                [float(row.get("target_weight", 0.0)) for row in holdings if isinstance(row, dict)]
                if isinstance(holdings, list)
                else []
            )
            candidates.append(
                {
                    "forecast_id": forecast_id,
                    "forecast_record_hash": record["record_hash"],
                    "forecast_sequence": record["sequence"],
                    "issued_as_of": record["issued_as_of"],
                    "source_decision_date": record.get("source_decision_date"),
                    "reason_code": QUARANTINE_REASON_CODE,
                    "validation_error": str(exc),
                    "maximum_position_weight": config.maximum_position_weight,
                    "minimum_positions": config.minimum_positions,
                    "observed_maximum_weight": max(weights, default=None),
                    "observed_positions": len(weights),
                }
            )
    return candidates


def quarantine_invalid_forecasts(
    runtime_root: Path,
    *,
    shadow_config_path: Path,
    actor_id: str,
    reason: str,
    confirmation: str,
    identity: LocalIdentity | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise ForwardQuarantineError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    if confirmation != QUARANTINE_CONFIRMATION:
        raise ForwardQuarantineError("forecast quarantine was not explicitly confirmed")
    if len(reason.strip()) < 8:
        raise ForwardQuarantineError("forecast quarantine needs a meaningful human reason")
    try:
        operator = verify_operator(
            runtime_root, actor_id=actor_id, actor_role="owner", identity=identity
        )
    except OperatorIdentityError as exc:
        raise ForwardQuarantineError(f"only the OS-bound owner can quarantine: {exc}") from exc
    candidates = quarantine_candidates(runtime_root, shadow_config_path=shadow_config_path)
    ledger_path = runtime_root / "state" / QUARANTINE_LEDGER
    existing = read_quarantine_ledger(ledger_path)
    proposed = list(existing)
    appended: list[dict[str, object]] = []
    for candidate in candidates:
        event = _new_event(
            proposed,
            occurred_at=observed_at,
            payload={
                **candidate,
                "actor_id": operator["actor_id"],
                "actor_role": operator["actor_role"],
                "subject_fingerprint": operator["subject_fingerprint"],
                "human_reason": reason.strip(),
            },
        )
        proposed.append(event)
        appended.append(event)
    if appended:
        append_chained_records(
            ledger_path,
            previous=existing,
            appended=appended,
            reader=read_quarantine_ledger,
            hash_key="event_hash",
            error_type=ForwardQuarantineError,
        )
    return {
        "status": "quarantined" if appended else "nothing_to_quarantine",
        "policy": QUARANTINE_POLICY,
        "forecasts_quarantined": len(appended),
        "forecast_ids": [str(event["payload"]["forecast_id"]) for event in appended],
        "ledger_events": len(proposed),
        "chain_tip": proposed[-1]["event_hash"] if proposed else None,
        "forward_ledger_rewritten": False,
        "limits_changed": False,
        "broker_connected": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def quarantine_summary(events: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    rows = []
    for forecast_id, event in sorted(events.items()):
        payload = event["payload"]
        assert isinstance(payload, dict)
        rows.append(
            {
                "forecast_id": forecast_id,
                "reason_code": payload.get("reason_code"),
                "observed_maximum_weight": payload.get("observed_maximum_weight"),
                "maximum_position_weight": payload.get("maximum_position_weight"),
                "quarantined_at": event["occurred_at"],
            }
        )
    return rows


def _new_event(
    existing: list[dict[str, object]], *, occurred_at: datetime, payload: dict[str, object]
) -> dict[str, object]:
    identity = {
        "event_type": "forecast_quarantined",
        "occurred_at": occurred_at.isoformat(),
        "payload": payload,
    }
    event: dict[str, object] = {
        "schema_version": 1,
        "sequence": len(existing) + 1,
        "event_id": f"quarantine-{_hash_json(identity)[:16]}",
        **identity,
        "previous_event_hash": str(existing[-1]["event_hash"]) if existing else None,
        "policy": QUARANTINE_POLICY,
        "broker_connected": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    event["event_hash"] = _event_hash(event)
    return event


def _event_hash(event: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in event.items() if key != "event_hash"})


def _hash_json(payload: object) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()
