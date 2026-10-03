"""Paper-account lifecycle: automatic closure and owner-signed retirement.

Closure is an append-only shadow event. A matured account keeps counting toward the promotion
gate; an expired or retired one stays visible but is excluded from maturity and continuity.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.operator_identity import (
    LocalIdentity,
    OperatorIdentityError,
    verify_operator,
)

LIFECYCLE_POLICY = "paper_account_lifecycle_v1"
LIFECYCLE_CONFIG_NAME = "account_lifecycle.json"
RETIREMENT_CONFIRMATION = "RETIRE ATLAS PAPER ACCOUNTS"
CLOSE_EVENT = "account_closed"
CLOSE_REASONS = ("matured", "expired_incomplete", "retired_by_owner")
COUNTED_CLOSE_REASONS = frozenset({"matured"})


class PaperLifecycleError(RuntimeError):
    """Raised when a paper account cannot be closed or retired safely."""


@dataclass(frozen=True)
class LifecycleConfig:
    schema_version: int
    policy: str
    close_after_eligible_sessions: int
    close_after_elapsed_sessions: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def load_lifecycle_config(path: Path) -> LifecycleConfig:
    expected = {
        "schema_version",
        "policy",
        "close_after_eligible_sessions",
        "close_after_elapsed_sessions",
    }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != expected:
            raise ValueError("fields do not match the lifecycle schema")
        config = LifecycleConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            close_after_eligible_sessions=int(payload["close_after_eligible_sessions"]),
            close_after_elapsed_sessions=int(payload["close_after_elapsed_sessions"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise PaperLifecycleError(f"invalid account-lifecycle config {path}: {exc}") from exc
    if config.schema_version != 1 or config.policy != LIFECYCLE_POLICY:
        raise PaperLifecycleError("account-lifecycle schema or policy is invalid")
    if not 1 <= config.close_after_eligible_sessions <= 756:
        raise PaperLifecycleError("close_after_eligible_sessions must be between 1 and 756")
    if not (config.close_after_eligible_sessions <= config.close_after_elapsed_sessions <= 1512):
        raise PaperLifecycleError(
            "close_after_elapsed_sessions must be at least the eligible-session target"
        )
    return config


def sibling_lifecycle_config(shadow_config_path: Path) -> LifecycleConfig | None:
    """The lifecycle policy lives next to the shadow config; absent means no auto-closure."""
    path = shadow_config_path.with_name(LIFECYCLE_CONFIG_NAME)
    return load_lifecycle_config(path) if path.is_file() else None


def account_closures(shadow_events: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    """Closure facts by forecast id, read from verified shadow events."""
    closures: dict[str, dict[str, object]] = {}
    for event in shadow_events:
        if event.get("event_type") != CLOSE_EVENT:
            continue
        payload = event.get("payload")
        if not isinstance(payload, dict) or payload.get("reason") not in CLOSE_REASONS:
            raise PaperLifecycleError("paper account closure event is invalid")
        forecast_id = str(event.get("forecast_id", ""))
        if not forecast_id or forecast_id in closures:
            raise PaperLifecycleError("paper account was closed more than once")
        closures[forecast_id] = {
            "forecast_id": forecast_id,
            "account_id": event.get("account_id"),
            "reason": payload["reason"],
            "close_date": str(payload["close_date"]),
            "counts_toward_gate": payload["reason"] in COUNTED_CLOSE_REASONS,
            "event_id": event.get("event_id"),
        }
    return closures


def excluded_forecast_ids(shadow_events: list[dict[str, object]]) -> set[str]:
    """Forecasts whose accounts closed without maturing; they never count toward the gate."""
    return {
        forecast_id
        for forecast_id, closure in account_closures(shadow_events).items()
        if closure["counts_toward_gate"] is not True
    }


def open_forward_records(
    forward_records: list[dict[str, object]],
    shadow_events: list[dict[str, object]],
    *,
    quarantined: set[str] | frozenset[str] = frozenset(),
) -> list[dict[str, object]]:
    """Forecasts that still hold or will hold paper positions."""
    closed = set(account_closures(shadow_events))
    return [
        record
        for record in forward_records
        if str(record.get("forecast_id")) not in closed
        and str(record.get("forecast_id")) not in quarantined
    ]


def planned_closure(
    *,
    eligible_dates: set[date],
    due_dates: list[date],
    config: LifecycleConfig,
) -> dict[str, object] | None:
    """Decide closure from sessions due after entry; pure and deterministic."""
    if len(eligible_dates) >= config.close_after_eligible_sessions:
        last_eligible = max(eligible_dates)
        expected = {day for day in due_dates if day <= last_eligible}
        if expected <= eligible_dates:
            return {
                "reason": "matured",
                "close_date": last_eligible.isoformat(),
                "eligible_sessions": len(eligible_dates),
                "elapsed_sessions": len(due_dates),
            }
    if len(due_dates) >= config.close_after_elapsed_sessions:
        return {
            "reason": "expired_incomplete",
            "close_date": due_dates[-1].isoformat(),
            "eligible_sessions": len(eligible_dates),
            "elapsed_sessions": len(due_dates),
        }
    return None


def eligible_dates_by_forecast(
    runtime_root: Path, shadow_events: list[dict[str, object]]
) -> dict[str, set[date]]:
    from atlas_finance.paper_sessions import _read_session_ledger, effective_paper_sessions

    sessions = _read_session_ledger(runtime_root / "state" / "paper_sessions.jsonl")
    result: dict[str, set[date]] = {}
    for row in effective_paper_sessions(sessions, shadow_events):
        if row.get("prospective_eligible") is True:
            result.setdefault(str(row["forecast_id"]), set()).add(
                date.fromisoformat(str(row["market_date"]))
            )
    return result


def retire_paper_accounts(
    runtime_root: Path,
    *,
    forecast_ids: list[str],
    shadow_config_path: Path,
    actor_id: str,
    reason: str,
    confirmation: str,
    as_of: date,
    identity: LocalIdentity | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    from atlas_finance.shadow_portfolio import (
        ShadowPortfolioError,
        _commit_event_ledger,
        _load_event_ledger,
        _new_event,
        load_shadow_portfolio_config,
        reconcile_shadow_events,
    )

    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise PaperLifecycleError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    if as_of > observed_at.date():
        raise PaperLifecycleError("future retirement dates are forbidden")
    if confirmation != RETIREMENT_CONFIRMATION:
        raise PaperLifecycleError("paper-account retirement was not explicitly confirmed")
    if len(reason.strip()) < 8:
        raise PaperLifecycleError("paper-account retirement needs a meaningful human reason")
    requested = list(dict.fromkeys(forecast_ids))
    if not requested:
        raise PaperLifecycleError("at least one forecast id is required")
    try:
        operator = verify_operator(
            runtime_root, actor_id=actor_id, actor_role="owner", identity=identity
        )
    except OperatorIdentityError as exc:
        raise PaperLifecycleError(f"only the OS-bound owner can retire accounts: {exc}") from exc
    try:
        config = load_shadow_portfolio_config(shadow_config_path)
        ledger_path = runtime_root / "state" / "shadow_portfolio.jsonl"
        events = _load_event_ledger(ledger_path)
        accounts = {
            str(account["forecast_id"]): account
            for account in reconcile_shadow_events(events, config=config)
        }
    except ShadowPortfolioError as exc:
        raise PaperLifecycleError(f"cannot trust the shadow ledger: {exc}") from exc
    proposed = list(events)
    appended: list[dict[str, object]] = []
    for forecast_id in requested:
        account = accounts.get(forecast_id)
        if account is None:
            raise PaperLifecycleError(f"no paper account exists for forecast: {forecast_id}")
        if account["status"] == "closed":
            continue
        event = _new_event(
            proposed,
            event_type=CLOSE_EVENT,
            account_id=str(account["account_id"]),
            forecast_id=forecast_id,
            occurred_as_of=as_of,
            payload={
                "reason": "retired_by_owner",
                "close_date": as_of.isoformat(),
                "status_at_closure": account["status"],
                "last_valuation_date": account["valuation_date"],
                "lifecycle_policy": LIFECYCLE_POLICY,
                "actor_id": operator["actor_id"],
                "actor_role": operator["actor_role"],
                "subject_fingerprint": operator["subject_fingerprint"],
                "human_reason": reason.strip(),
                "recorded_at": observed_at.isoformat(),
            },
        )
        proposed.append(event)
        appended.append(event)
    if appended:
        try:
            reconcile_shadow_events(proposed, config=config)
            _commit_event_ledger(ledger_path, events, appended)
        except ShadowPortfolioError as exc:
            raise PaperLifecycleError(f"retirement could not be sealed: {exc}") from exc
    return {
        "status": "retired" if appended else "nothing_to_retire",
        "policy": LIFECYCLE_POLICY,
        "accounts_retired": len(appended),
        "forecast_ids": [str(event["forecast_id"]) for event in appended],
        "ledger_events": len(proposed),
        "chain_tip": proposed[-1]["event_hash"] if proposed else None,
        "history_rewritten": False,
        "limits_changed": False,
        "broker_connected": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
