from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.market_calendar import CALENDAR_VERSION, due_market_dates
from atlas_finance.paper_sessions import effective_paper_sessions
from atlas_finance.quant.forward_validation import ForwardValidationError, read_forward_records
from atlas_finance.shadow_portfolio import SHADOW_POLICY
from atlas_finance.storage import Warehouse

CONTINUITY_POLICY = "prospective_session_continuity_v1"
PAPER_SESSION_POLICY = "continuous_paper_sessions_no_broker_v1"


class SessionContinuityError(RuntimeError):
    """Raised when expected market-session continuity cannot be verified."""


@dataclass(frozen=True)
class SessionContinuityConfig:
    schema_version: int
    policy: str
    maximum_missing_sessions: int
    minimum_capture_rate: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class SessionContinuityOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    forecasts: tuple[dict[str, object], ...]


def load_session_continuity_config(path: Path) -> SessionContinuityConfig:
    expected = set(SessionContinuityConfig.__dataclass_fields__)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != expected:
            raise ValueError("fields do not match the session-continuity schema")
        config = SessionContinuityConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            maximum_missing_sessions=int(payload["maximum_missing_sessions"]),
            minimum_capture_rate=float(payload["minimum_capture_rate"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise SessionContinuityError(f"invalid continuity config {path}: {exc}") from exc
    if config.schema_version != 1 or config.policy != CONTINUITY_POLICY:
        raise SessionContinuityError("session-continuity schema or policy is invalid")
    if not 0 <= config.maximum_missing_sessions <= 10:
        raise SessionContinuityError("maximum missing sessions is outside the safe range")
    if not 0.9 <= config.minimum_capture_rate <= 1.0:
        raise SessionContinuityError("minimum capture rate must remain between 0.9 and 1.0")
    return config


def inspect_session_continuity(
    runtime_root: Path,
    *,
    config_path: Path,
    as_of: date,
    now: datetime | None = None,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise SessionContinuityError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    config = load_session_continuity_config(config_path)
    try:
        forward_records = read_forward_records(
            runtime_root / "state" / "quant_forward_validation.jsonl"
        )
    except (ForwardValidationError, OSError) as exc:
        raise SessionContinuityError(f"cannot trust the forward ledger: {exc}") from exc
    shadow_events = _read_shadow_ledger(runtime_root / "state" / "shadow_portfolio.jsonl")
    shadow_tip = str(shadow_events[-1]["event_hash"]) if shadow_events else None
    from atlas_finance.forward_quarantine import ForwardQuarantineError, quarantined_forecasts
    from atlas_finance.paper_lifecycle import PaperLifecycleError, account_closures

    try:
        quarantined = quarantined_forecasts(runtime_root, forward_records)
        closures = account_closures(shadow_events)
    except (ForwardQuarantineError, PaperLifecycleError) as exc:
        raise SessionContinuityError(f"cannot trust quarantine or closure evidence: {exc}") from exc
    forward_records = [
        record for record in forward_records if str(record["forecast_id"]) not in quarantined
    ]
    entry_by_forecast: dict[str, date] = {}
    for event in shadow_events:
        if event.get("event_type") != "entry_simulated":
            continue
        forecast_id = str(event["forecast_id"])
        entry_date = date.fromisoformat(str(event["occurred_as_of"]))
        prior = entry_by_forecast.get(forecast_id)
        if prior is not None and prior != entry_date:
            raise SessionContinuityError("shadow ledger has conflicting entry dates")
        entry_by_forecast[forecast_id] = entry_date
    sessions = _read_session_ledger(runtime_root / "state" / "paper_sessions.jsonl")
    session_tip = str(sessions[-1]["record_hash"]) if sessions else None
    excluded_entry_sessions = len(sessions)
    sessions = effective_paper_sessions(sessions, shadow_events)
    excluded_entry_sessions -= len(sessions)
    warehouse = Warehouse(
        runtime_root / "data" / "atlas.duckdb",
        read_only=True,
        observed_before=observed_at,
    )
    if forward_records and not warehouse.path.is_file():
        raise SessionContinuityError("the analytical warehouse is unavailable")
    session_by_forecast: dict[str, list[dict[str, object]]] = {}
    for session in sessions:
        session_by_forecast.setdefault(str(session["forecast_id"]), []).append(session)
    forecast_results: list[dict[str, object]] = []
    all_expected_dates: list[date] = []
    total_captured = 0
    total_missing = 0
    total_ineligible = 0
    total_market_data_gaps = 0
    excluded_forecasts = 0
    excluded_missing = 0
    snapshot_rows = []
    all_symbols = sorted({str(h["symbol"]) for r in forward_records for h in r["holdings"]})
    for symbol in all_symbols:
        frame = warehouse.load_market_prices(symbol, as_of=as_of.isoformat())
        snapshot_rows.extend(
            (symbol, str(row["date"]), str(row["source_hash"])) for row in frame.to_dicts()
        )
    market_fingerprint = _hash_json(snapshot_rows)
    for record in forward_records:
        forecast_id = str(record["forecast_id"])
        holdings = record.get("holdings")
        if not isinstance(holdings, list) or not holdings:
            raise SessionContinuityError("forward forecast holdings are invalid")
        symbols = [str(row["symbol"]) for row in holdings]
        issued_as_of = date.fromisoformat(str(record["issued_as_of"]))
        entry_date = entry_by_forecast.get(forecast_id)
        closure = closures.get(forecast_id)
        # A closed account owes sessions only up to its closing date.
        horizon = (
            min(as_of, date.fromisoformat(str(closure["close_date"]))) if closure else as_of
        )
        counted = closure is None or closure["counts_toward_gate"] is True
        measurable = entry_date is not None and entry_date <= horizon
        expected_dates, market_data_gap_dates = (
            _market_date_coverage(warehouse, symbols=symbols, after=entry_date, as_of=horizon)
            if measurable
            else ([], [])
        )
        due_dates = (
            due_market_dates(after=entry_date, as_of=horizon, now=observed_at)
            if measurable
            else []
        )
        no_ingestion_dates = set(due_dates) - set(expected_dates) - set(market_data_gap_dates)
        market_data_gap_dates = sorted(set(market_data_gap_dates) & set(due_dates))
        expected_dates = due_dates
        expected_set = set(expected_dates)
        forecast_sessions = session_by_forecast.get(forecast_id, [])
        visible_sessions = [
            row for row in forecast_sessions if date.fromisoformat(str(row["market_date"])) <= as_of
        ]
        captured_dates = {
            date.fromisoformat(str(row["market_date"]))
            for row in visible_sessions
            if row.get("prospective_eligible") is True
        }
        ineligible_dates = {
            date.fromisoformat(str(row["market_date"]))
            for row in visible_sessions
            if row.get("prospective_eligible") is not True
        }
        unexpected = (captured_dates | ineligible_dates) - expected_set
        if unexpected:
            raise SessionContinuityError(
                f"paper sessions have no matching common market date: {forecast_id}"
            )
        missing_dates = expected_set - captured_dates
        capture_rate = len(captured_dates) / len(expected_dates) if expected_dates else 1.0
        forecast_results.append(
            {
                "forecast_id": forecast_id,
                "issued_as_of": issued_as_of.isoformat(),
                "entry_date": entry_date.isoformat() if entry_date else None,
                "account_status": (
                    "closed" if closure else "active" if entry_date else "awaiting_entry"
                ),
                "close_reason": closure["reason"] if closure else None,
                "close_date": closure["close_date"] if closure else None,
                "counts_toward_gate": counted,
                "symbols": symbols,
                "expected_sessions": len(expected_dates),
                "captured_eligible_sessions": len(captured_dates),
                "ineligible_sessions": len(ineligible_dates),
                "missing_sessions": len(missing_dates),
                "market_data_gap_sessions": len(market_data_gap_dates),
                "capture_rate": capture_rate,
                "expected_dates": [value.isoformat() for value in expected_dates],
                "captured_dates": [value.isoformat() for value in sorted(captured_dates)],
                "ineligible_dates": [value.isoformat() for value in sorted(ineligible_dates)],
                "missing_dates": [value.isoformat() for value in sorted(missing_dates)],
                "market_data_gap_dates": [value.isoformat() for value in market_data_gap_dates],
                "no_ingestion_dates": [value.isoformat() for value in sorted(no_ingestion_dates)],
                "blocking_checks_passed": (
                    len(missing_dates) <= config.maximum_missing_sessions
                    and capture_rate >= config.minimum_capture_rate
                    and not market_data_gap_dates
                ),
            }
        )
        if not counted:
            # Retired or expired accounts keep their gaps visible but leave the gate.
            excluded_forecasts += 1
            excluded_missing += len(missing_dates)
            continue
        all_expected_dates.extend(expected_dates)
        total_captured += len(captured_dates)
        total_missing += len(missing_dates)
        total_ineligible += len(ineligible_dates)
        total_market_data_gaps += len(market_data_gap_dates)
    capture_rate = total_captured / len(all_expected_dates) if all_expected_dates else 1.0
    blocking_checks_passed = (
        total_missing <= config.maximum_missing_sessions
        and capture_rate >= config.minimum_capture_rate
        and total_market_data_gaps == 0
        and all(
            row["blocking_checks_passed"] is True
            for row in forecast_results
            if row["counts_toward_gate"] is True
        )
    )
    identity = {
        "as_of": as_of.isoformat(),
        "session_tip": session_tip,
        "shadow_tip": shadow_tip,
        "expected_sessions": len(all_expected_dates),
        "missing_sessions": total_missing,
        "market_data_gap_sessions": total_market_data_gaps,
    }
    run_id = f"continuity-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-{_hash_json(identity)[:8]}"
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": "continuous" if blocking_checks_passed else "gap_detected",
        "policy": config.policy,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        "forecasts_seen": len(forward_records),
        "expected_sessions": len(all_expected_dates),
        "captured_eligible_sessions": total_captured,
        "ineligible_sessions": total_ineligible,
        "excluded_entry_sessions": excluded_entry_sessions,
        "calendar_version": CALENDAR_VERSION,
        "missing_sessions": total_missing,
        "market_data_gap_sessions": total_market_data_gaps,
        "capture_rate": capture_rate,
        "quarantined_forecasts": len(quarantined),
        "excluded_closed_forecasts": excluded_forecasts,
        "excluded_missing_sessions": excluded_missing,
        "earliest_expected_market_date": (
            min(all_expected_dates).isoformat() if all_expected_dates else None
        ),
        "latest_expected_market_date": (
            max(all_expected_dates).isoformat() if all_expected_dates else None
        ),
        "session_ledger_tip": session_tip,
        "shadow_ledger_tip": shadow_tip,
        "market_fingerprint": market_fingerprint,
        "blocking_checks_passed": blocking_checks_passed,
        "backfill_counts_as_maturity": False,
        "broker_connected": False,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    return summary, forecast_results


def evaluate_session_continuity(
    runtime_root: Path,
    *,
    config_path: Path,
    as_of: date,
    now: datetime | None = None,
) -> SessionContinuityOutcome:
    summary, forecast_results = inspect_session_continuity(
        runtime_root,
        config_path=config_path,
        as_of=as_of,
        now=now,
    )
    config = load_session_continuity_config(config_path)
    run_id = str(summary["run_id"])
    total_missing = int(summary["missing_sessions"])
    capture_rate = float(summary["capture_rate"])
    total_market_data_gaps = int(summary["market_data_gap_sessions"])
    blocking_checks_passed = summary["blocking_checks_passed"] is True
    artifact_dir = runtime_root / "artifacts" / "session_continuity" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "forecasts.json", forecast_results)
    _write_json(artifact_dir / "config.json", config.to_dict())
    audit = {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": blocking_checks_passed,
        "checks": [
            _check("session_chain_verified", True),
            _check("shadow_chain_verified", True),
            _check(
                "missing_sessions_within_limit",
                total_missing <= config.maximum_missing_sessions,
            ),
            _check("capture_rate_met", capture_rate >= config.minimum_capture_rate),
            _check("market_data_coverage_complete", total_market_data_gaps == 0),
            _check("backfill_not_promoted", True),
            _check("orders_absent", True),
        ],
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
    return SessionContinuityOutcome(run_id, artifact_dir, summary, tuple(forecast_results))


def _market_date_coverage(
    warehouse: Warehouse, *, symbols: list[str], after: date, as_of: date
) -> tuple[list[date], list[date]]:
    histories: list[set[date]] = []
    for symbol in symbols:
        frame = warehouse.load_market_prices(symbol, as_of=as_of.isoformat())
        dates = {
            value
            for value in frame["date"].to_list()
            if isinstance(value, date) and after < value <= as_of
        }
        histories.append(dates)
    if not histories:
        return [], []
    union = set.union(*histories)
    common = set.intersection(*histories)
    return sorted(common), sorted(union - common)


def _read_shadow_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    rows: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SessionContinuityError("shadow ledger contains invalid JSON") from exc
        if not isinstance(row, dict):
            raise SessionContinuityError("shadow event is invalid")
        expected_hash = _hash_json(
            {key: value for key, value in row.items() if key != "event_hash"}
        )
        if (
            row.get("sequence") != line_number
            or row.get("previous_event_hash") != previous_hash
            or row.get("event_hash") != expected_hash
            or row.get("policy") != SHADOW_POLICY
        ):
            raise SessionContinuityError("shadow ledger chain is invalid")
        if (
            row.get("broker_connected") is not False
            or row.get("credentials_used") is not False
            or row.get("orders_sent") != 0
            or row.get("live_trading") is not False
        ):
            raise SessionContinuityError("shadow ledger violates paper-only invariants")
        previous_hash = str(row["event_hash"])
        rows.append(row)
    return rows


def _read_session_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    rows: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SessionContinuityError("paper-session ledger contains invalid JSON") from exc
        if not isinstance(row, dict):
            raise SessionContinuityError("paper-session record is invalid")
        expected_hash = _hash_json(
            {key: value for key, value in row.items() if key != "record_hash"}
        )
        if (
            row.get("sequence") != line_number
            or row.get("previous_record_hash") != previous_hash
            or row.get("record_hash") != expected_hash
            or row.get("policy") != PAPER_SESSION_POLICY
        ):
            raise SessionContinuityError("paper-session ledger chain is invalid")
        if row.get("orders_sent") != 0 or row.get("live_trading") is not False:
            raise SessionContinuityError("paper-session no-order invariant is violated")
        previous_hash = str(row["record_hash"])
        rows.append(row)
    return rows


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
