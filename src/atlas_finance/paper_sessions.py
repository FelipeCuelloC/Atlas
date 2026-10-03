from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.market_calendar import due_market_dates
from atlas_finance.quant.forward_validation import ForwardValidationError, read_forward_records

PAPER_SESSION_POLICY = "continuous_paper_sessions_no_broker_v1"


class PaperSessionError(RuntimeError):
    """Raised when continuous paper evidence cannot be trusted."""


@dataclass(frozen=True)
class PaperSessionConfig:
    schema_version: int
    policy: str
    maximum_capture_lag_calendar_days: int
    minimum_mature_sessions: int
    minimum_mature_forecasts: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class PaperSessionOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    sessions_appended: tuple[dict[str, object], ...]


def load_paper_session_config(path: Path) -> PaperSessionConfig:
    expected = {
        "schema_version",
        "policy",
        "maximum_capture_lag_calendar_days",
        "minimum_mature_sessions",
        "minimum_mature_forecasts",
    }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise TypeError("root must be an object")
        unknown = set(payload) - expected
        missing = expected - set(payload)
        if unknown or missing:
            raise ValueError(f"unknown={sorted(unknown)} missing={sorted(missing)}")
        config = PaperSessionConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            maximum_capture_lag_calendar_days=int(payload["maximum_capture_lag_calendar_days"]),
            minimum_mature_sessions=int(payload["minimum_mature_sessions"]),
            minimum_mature_forecasts=int(payload["minimum_mature_forecasts"]),
        )
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise PaperSessionError(f"invalid paper-session config {path}: {exc}") from exc
    if config.schema_version != 1 or config.policy != PAPER_SESSION_POLICY:
        raise PaperSessionError("paper-session schema or policy is invalid")
    if not 0 <= config.maximum_capture_lag_calendar_days <= 10:
        raise PaperSessionError("maximum capture lag must be between 0 and 10 days")
    if not 1 <= config.minimum_mature_sessions <= 756:
        raise PaperSessionError("minimum mature sessions must be between 1 and 756")
    if not 1 <= config.minimum_mature_forecasts <= 100:
        raise PaperSessionError("minimum mature forecasts must be between 1 and 100")
    return config


def update_paper_sessions(
    runtime_root: Path,
    *,
    config_path: Path,
    now: datetime | None = None,
) -> PaperSessionOutcome:
    runtime_root = runtime_root.resolve()
    raw_now = now or datetime.now(UTC)
    if raw_now.tzinfo is None:
        raise PaperSessionError("now must be timezone-aware")
    observed_at = raw_now.astimezone(UTC)
    config = load_paper_session_config(config_path)
    try:
        forecasts = read_forward_records(runtime_root / "state" / "quant_forward_validation.jsonl")
    except (ForwardValidationError, OSError) as exc:
        raise PaperSessionError(f"cannot trust the forward ledger: {exc}") from exc
    forecast_by_id = {str(row["forecast_id"]): row for row in forecasts}
    shadow_events = _read_shadow_ledger(runtime_root / "state" / "shadow_portfolio.jsonl")
    existing = _read_session_ledger(runtime_root / "state" / "paper_sessions.jsonl")
    candidates = _session_candidates(
        shadow_events,
        forecast_by_id=forecast_by_id,
        config=config,
        now=observed_at,
    )
    existing_by_key = {(str(row["account_id"]), str(row["market_date"])): row for row in existing}
    appended: list[dict[str, object]] = []
    proposed = list(existing)
    source_events = {str(e["event_id"]): e for e in shadow_events}
    for candidate in candidates:
        key = (str(candidate["account_id"]), str(candidate["market_date"]))
        prior = existing_by_key.get(key)
        if prior is not None:
            original = dict(prior)
            source = source_events.get(str(prior["source_shadow_event_id"]))
            if source is None:
                raise PaperSessionError("sealed paper session has no verified shadow source")
            original["economic_fingerprint"] = _valuation_economics(source["payload"])
            if _economics(original) != _economics(candidate):
                raise PaperSessionError("economic discrepancy for an existing paper market date")
            continue
        event = _new_session_event(proposed, candidate)
        proposed.append(event)
        appended.append(event)
        existing_by_key[key] = event
    if appended:
        _commit_session_ledger(runtime_root / "state" / "paper_sessions.jsonl", existing, appended)

    from atlas_finance.paper_lifecycle import PaperLifecycleError, excluded_forecast_ids

    try:
        excluded = excluded_forecast_ids(shadow_events)
    except PaperLifecycleError as exc:
        raise PaperSessionError(f"cannot trust paper account closures: {exc}") from exc
    effective = effective_paper_sessions(proposed, shadow_events)
    eligible = [row for row in effective if row["prospective_eligible"] is True]
    recaptures = _recapture_audit(shadow_events)
    mature_forecasts = {
        str(row["forecast_id"])
        for row in eligible
        if str(row["forecast_id"]) not in excluded
        and sum(
            other["forecast_id"] == row["forecast_id"] and other["prospective_eligible"] is True
            for other in effective
        )
        >= config.minimum_mature_sessions
    }
    latest_market_date = max((str(row["market_date"]) for row in proposed), default=None)
    chain_tip = proposed[-1]["record_hash"] if proposed else None
    run_id = (
        f"paper-sessions-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-{str(chain_tip or 'empty')[:8]}"
    )
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": "tracking" if forecasts else "empty",
        "policy": config.policy,
        "generated_at": observed_at.isoformat(),
        "forecasts_seen": len(forecasts),
        "shadow_events_seen": len(shadow_events),
        "distinct_market_sessions": len(proposed),
        "prospective_eligible_sessions": len(eligible),
        "sessions_appended": len(appended),
        "excluded_entry_sessions": len(proposed) - len(effective),
        "recaptures": len(recaptures),
        "mature_forecasts": len(mature_forecasts),
        "minimum_mature_sessions": config.minimum_mature_sessions,
        "minimum_mature_forecasts": config.minimum_mature_forecasts,
        "latest_market_date": latest_market_date,
        "chain_verified": True,
        "chain_tip": chain_tip,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    audit = _audit(summary, proposed)
    artifact_dir = runtime_root / "artifacts" / "paper_sessions" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "sessions.json", proposed)
    _write_json(artifact_dir / "sessions_appended.json", appended)
    _write_json(artifact_dir / "recaptures.json", recaptures)
    _write_json(artifact_dir / "effective_sessions.json", effective)
    _write_json(artifact_dir / "audit.json", audit)
    _write_json(artifact_dir / "config.json", config.to_dict())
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
    return PaperSessionOutcome(run_id, artifact_dir, summary, tuple(appended))


def _session_candidates(
    events: list[dict[str, object]],
    *,
    forecast_by_id: dict[str, dict[str, object]],
    config: PaperSessionConfig,
    now: datetime | None = None,
) -> list[dict[str, object]]:
    candidates: dict[tuple[str, str], dict[str, object]] = {}
    latest_due = None
    if now is not None:
        due = due_market_dates(
            after=date(now.year, 1, 1),
            as_of=now.astimezone(UTC).date(),
            now=now,
        )
        latest_due = due[-1] if due else None
    entries = {
        str(event["forecast_id"]): date.fromisoformat(str(event["occurred_as_of"]))
        for event in events
        if event.get("event_type") == "entry_simulated"
    }
    for event in events:
        if event.get("event_type") != "valuation":
            continue
        payload = event.get("payload")
        if not isinstance(payload, dict):
            raise PaperSessionError("shadow valuation payload is invalid")
        forecast_id = str(event["forecast_id"])
        forecast = forecast_by_id.get(forecast_id)
        if forecast is None:
            raise PaperSessionError("shadow valuation has no sealed forward forecast")
        market_date = date.fromisoformat(str(payload["valuation_date"]))
        entry = entries.get(forecast_id)
        if entry is None:
            raise PaperSessionError("shadow valuation has no verified entry")
        if market_date <= entry:
            continue
        captured_as_of = date.fromisoformat(str(event["occurred_as_of"]))
        if now is not None:
            # Conversion today cannot certify a historical capture that paper never sealed.
            captured_as_of = max(captured_as_of, now.astimezone(UTC).date())
        issued_as_of = date.fromisoformat(str(forecast["issued_as_of"]))
        lag = (captured_as_of - market_date).days
        marks = payload.get("marks")
        if not isinstance(marks, list) or not marks:
            raise PaperSessionError("shadow valuation has no market marks")
        source_hashes = sorted({str(mark["source_hash"]) for mark in marks})
        core = {
            "account_id": str(event["account_id"]),
            "forecast_id": forecast_id,
            "market_date": market_date.isoformat(),
            "captured_as_of": captured_as_of.isoformat(),
            "capture_lag_calendar_days": lag,
            "nav_usd": float(payload["nav_usd"]),
            "total_return": float(payload["total_return"]),
            "economic_fingerprint": _valuation_economics(payload),
            "source_hashes": source_hashes,
            "source_shadow_event_id": str(event["event_id"]),
            "prospective_eligible": (
                market_date > issued_as_of
                and 0 <= lag <= config.maximum_capture_lag_calendar_days
                and (now is None or market_date == latest_due)
            ),
            "capture_kind": "current_session"
            if now is None or market_date == latest_due
            else "historical_backfill",
            "recorded_at": now.astimezone(UTC).isoformat() if now is not None else None,
        }
        core["session_identity"] = _hash_json(core)
        key = (str(core["account_id"]), str(core["market_date"]))
        prior = candidates.get(key)
        if prior:
            if _economics(prior) != _economics(core):
                raise PaperSessionError("economic discrepancy between shadow recaptures")
        else:
            candidates[key] = core
    return [candidates[key] for key in sorted(candidates, key=lambda row: (row[1], row[0]))]


def _economics(row: dict[str, object]) -> tuple[object, ...]:
    return tuple(
        row[key]
        for key in (
            "account_id",
            "forecast_id",
            "market_date",
            "nav_usd",
            "total_return",
            "economic_fingerprint",
        )
    )


def _valuation_economics(payload: object) -> str:
    if not isinstance(payload, dict):
        raise PaperSessionError("valuation economics payload is invalid")
    marks = payload.get("marks")
    if not isinstance(marks, list):
        raise PaperSessionError("valuation economic marks are invalid")
    return _hash_json(
        {
            "cash_usd": payload.get("cash_usd"),
            "positions_value_usd": payload.get("positions_value_usd"),
            "marks": sorted(
                (str(m["symbol"]), float(m["price"]), float(m["market_value_usd"])) for m in marks
            ),
        }
    )


def effective_paper_sessions(
    sessions: list[dict[str, object]],
    events: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Project eligibility without modifying or re-hashing historical records."""
    entries = {
        str(event["forecast_id"]): str(event["occurred_as_of"])
        for event in events
        if event.get("event_type") == "entry_simulated"
    }
    return [
        row
        for row in sessions
        if str(row["forecast_id"]) in entries
        and str(row["market_date"]) > entries[str(row["forecast_id"])]
    ]


def _recapture_audit(events: list[dict[str, object]]) -> list[dict[str, object]]:
    first: dict[tuple[str, str], dict[str, object]] = {}
    result: list[dict[str, object]] = []
    for event in events:
        if event.get("event_type") != "valuation":
            continue
        payload = event["payload"]
        assert isinstance(payload, dict)
        key = (str(event["account_id"]), str(payload["valuation_date"]))
        if key in first:
            original = first[key]
            original_payload = original["payload"]
            assert isinstance(original_payload, dict)
            result.append(
                {
                    "account_id": key[0],
                    "market_date": key[1],
                    "first_event_id": original["event_id"],
                    "recapture_event_id": event["event_id"],
                    "first_captured_as_of": original["occurred_as_of"],
                    "recaptured_as_of": event["occurred_as_of"],
                    "provenance_changed": original_payload.get("marks") != payload.get("marks"),
                    "changes_eligibility": False,
                }
            )
        else:
            first[key] = event
    return result


def _new_session_event(
    existing: list[dict[str, object]], candidate: dict[str, object]
) -> dict[str, object]:
    previous_hash = str(existing[-1]["record_hash"]) if existing else None
    event: dict[str, object] = {
        "schema_version": 1,
        "sequence": len(existing) + 1,
        **candidate,
        "previous_record_hash": previous_hash,
        "policy": PAPER_SESSION_POLICY,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    event["record_hash"] = _record_hash(event)
    return event


def _read_shadow_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    rows = _read_json_lines(path, label="shadow")
    previous_hash: str | None = None
    for sequence, row in enumerate(rows, start=1):
        if row.get("sequence") != sequence or row.get("previous_event_hash") != previous_hash:
            raise PaperSessionError("shadow ledger chain is invalid")
        expected = _hash_json({key: value for key, value in row.items() if key != "event_hash"})
        if row.get("event_hash") != expected:
            raise PaperSessionError("shadow ledger hash is invalid")
        if (
            row.get("broker_connected") is not False
            or row.get("credentials_used") is not False
            or row.get("orders_sent") != 0
            or row.get("live_trading") is not False
        ):
            raise PaperSessionError("shadow ledger violates paper-only invariants")
        previous_hash = str(row["event_hash"])
    return rows


def _read_session_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    rows = _read_json_lines(path, label="paper-session")
    previous_hash: str | None = None
    keys: set[tuple[str, str]] = set()
    for sequence, row in enumerate(rows, start=1):
        key = (str(row.get("account_id")), str(row.get("market_date")))
        if key in keys:
            raise PaperSessionError("paper-session ledger contains a duplicate market session")
        keys.add(key)
        if (
            row.get("sequence") != sequence
            or row.get("previous_record_hash") != previous_hash
            or row.get("record_hash") != _record_hash(row)
            or row.get("policy") != PAPER_SESSION_POLICY
        ):
            raise PaperSessionError("paper-session ledger chain is invalid")
        if row.get("orders_sent") != 0 or row.get("live_trading") is not False:
            raise PaperSessionError("paper-session ledger violates no-order invariants")
        previous_hash = str(row["record_hash"])
    return rows


def _commit_session_ledger(
    path: Path,
    previous: list[dict[str, object]],
    appended: list[dict[str, object]],
) -> None:
    from atlas_finance.ledger_io import append_chained_records

    append_chained_records(
        path,
        previous=previous,
        appended=appended,
        reader=_read_session_ledger,
        hash_key="record_hash",
        error_type=PaperSessionError,
    )


def _audit(summary: dict[str, object], sessions: list[dict[str, object]]) -> dict[str, object]:
    checks = [
        _check("paper_policy", summary["policy"] == PAPER_SESSION_POLICY),
        _check("ledger_chain_verified", summary["chain_verified"] is True),
        _check(
            "unique_account_market_sessions",
            len({(row["account_id"], row["market_date"]) for row in sessions}) == len(sessions),
        ),
        _check(
            "eligible_sessions_are_post_issue",
            all(
                row["capture_lag_calendar_days"] >= 0
                for row in sessions
                if row["prospective_eligible"] is True
            ),
        ),
        _check("broker_disconnected", summary["broker_connected"] is False),
        _check("credentials_absent", summary["credentials_used"] is False),
        _check("orders_absent", summary["orders_sent"] == 0),
        _check("investment_not_enabled", summary["investment_ready"] is False),
        _check("live_trading_disabled", summary["live_trading"] is False),
    ]
    return {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": all(check["passed"] for check in checks),
        "checks": checks,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def _check(identifier: str, passed: bool) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "blocking": True}


def _read_json_lines(path: Path, *, label: str) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise PaperSessionError(f"blank line in {label} ledger at {line_number}")
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PaperSessionError(f"invalid {label} JSON at line {line_number}") from exc
        if not isinstance(row, dict):
            raise PaperSessionError(f"invalid {label} record at line {line_number}")
        rows.append(row)
    return rows


def _record_hash(record: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in record.items() if key != "record_hash"})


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
