from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

FORWARD_POLICY = "research_only_append_only_no_orders"


class ForwardValidationError(ValueError):
    """Raised when a prospective record or its append-only chain is invalid."""


@dataclass(frozen=True)
class ForwardValidationConfig:
    schema_version: int
    policy: str
    strategy_id: str
    horizons_sessions: tuple[int, ...]
    entry_cost_bps: float
    minimum_positions: int
    maximum_position_weight: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["horizons_sessions"] = list(self.horizons_sessions)
        return payload


@dataclass(frozen=True)
class ForwardValidationResult:
    evaluations: pl.DataFrame
    current_record: dict[str, object]
    payload: dict[str, object]
    append_required: bool
    ledger_path: Path
    expected_previous_hash: str | None


def load_forward_validation_config(path: Path) -> ForwardValidationConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        config = ForwardValidationConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            strategy_id=str(payload["strategy_id"]),
            horizons_sessions=tuple(int(value) for value in payload["horizons_sessions"]),
            entry_cost_bps=float(payload["entry_cost_bps"]),
            minimum_positions=int(payload["minimum_positions"]),
            maximum_position_weight=float(payload.get("maximum_position_weight", 1.0)),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ForwardValidationError(f"invalid forward-validation config {path}: {exc}") from exc
    _validate_config(config)
    return config


def prepare_forward_validation(
    ledger_path: Path,
    features: pl.DataFrame,
    *,
    latest_portfolio: dict[str, object],
    as_of: date,
    issued_at: datetime,
    data_sha256: str,
    config: ForwardValidationConfig,
    register_current: bool = True,
) -> ForwardValidationResult:
    _validate_config(config)
    _validate_features(features, as_of=as_of)
    records = _load_ledger(ledger_path)
    if not register_current:
        evaluations = _evaluate_records(records, features, as_of=as_of)
        complete = evaluations.filter(pl.col("status") == "complete")
        pending = evaluations.filter(pl.col("status") == "pending")
        return ForwardValidationResult(
            evaluations=evaluations,
            current_record={
                "status": "historical_replay_not_registered",
                "issued_as_of": as_of.isoformat(),
                "forecast_id": None,
                "recommendation": None,
                "live_trading": False,
            },
            payload={
                "schema_version": 1,
                "status": "historical_replay_not_registered",
                "policy": config.policy,
                "chain_verified": True,
                "ledger_records": len(records),
                "chain_tip": records[-1]["record_hash"] if records else None,
                "current_forecast_id": None,
                "current_issued_as_of": None,
                "append_required": False,
                "evaluation_rows": evaluations.height,
                "complete_evaluations": complete.height,
                "pending_evaluations": pending.height,
                "horizons_sessions": list(config.horizons_sessions),
                "entry_cost_bps": config.entry_cost_bps,
                "temporal_rule": "only sessions strictly after issued_as_of can affect evaluation",
                "ledger_assurance": "hash-chained and rewrite-evident, not tamper-proof",
                "automatic_promotion": None,
                "recommendation": None,
                "investment_ready": False,
                "live_trading": False,
            },
            append_required=False,
            ledger_path=ledger_path,
            expected_previous_hash=(str(records[-1]["record_hash"]) if records else None),
        )
    current_identity = _forecast_identity(
        latest_portfolio,
        as_of=as_of,
        data_sha256=data_sha256,
        config=config,
    )
    forecast_id = _forecast_id(current_identity)
    same_day = [record for record in records if record["issued_as_of"] == as_of.isoformat()]
    existing = next(
        (record for record in same_day if record["forecast_id"] == forecast_id), None
    )
    if same_day and existing is None:
        raise ForwardValidationError(
            "a different forward record already exists for this as-of date; "
            "retrospective replacement is forbidden"
        )
    if records and as_of < date.fromisoformat(str(records[-1]["issued_as_of"])):
        raise ForwardValidationError(
            "forward records cannot be appended out of chronological order"
        )
    evidence_fingerprint = _forecast_evidence_fingerprint(current_identity)
    equivalent = next(
        (
            record
            for record in reversed(records)
            if _forecast_evidence_fingerprint(record) == evidence_fingerprint
        ),
        None,
    )

    expected_previous_hash = (
        str(records[-1]["record_hash"]) if records else None
    )
    append_required = existing is None and equivalent is None
    if append_required:
        _validate_issued_at(issued_at, as_of=as_of)
        record: dict[str, object] = {
            **current_identity,
            "sequence": len(records) + 1,
            "forecast_id": forecast_id,
            "issued_at": issued_at.astimezone(UTC).isoformat(),
            "previous_record_hash": expected_previous_hash,
            "recommendation": None,
            "automatic_promotion": None,
            "investment_ready": False,
            "live_trading": False,
        }
        record["record_hash"] = _record_hash(record)
    else:
        record = existing or equivalent
        assert record is not None

    projected_records = [*records, record] if append_required else records
    evaluations = _evaluate_records(projected_records, features, as_of=as_of)
    complete = evaluations.filter(pl.col("status") == "complete")
    pending = evaluations.filter(pl.col("status") == "pending")
    payload: dict[str, object] = {
        "schema_version": 1,
        "status": "tracking",
        "policy": config.policy,
        "chain_verified": True,
        "ledger_records": len(projected_records),
        "chain_tip": projected_records[-1]["record_hash"],
        "current_forecast_id": record["forecast_id"],
        "current_issued_as_of": record["issued_as_of"],
        "append_required": append_required,
        "duplicate_evidence_suppressed": existing is None and equivalent is not None,
        "requested_as_of": as_of.isoformat(),
        "evaluation_rows": evaluations.height,
        "complete_evaluations": complete.height,
        "pending_evaluations": pending.height,
        "horizons_sessions": list(config.horizons_sessions),
        "entry_cost_bps": config.entry_cost_bps,
        "temporal_rule": "only sessions strictly after issued_as_of can affect evaluation",
        "ledger_assurance": "hash-chained and rewrite-evident, not tamper-proof",
        "automatic_promotion": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    return ForwardValidationResult(
        evaluations=evaluations,
        current_record=record,
        payload=payload,
        append_required=append_required,
        ledger_path=ledger_path,
        expected_previous_hash=expected_previous_hash,
    )


def commit_forward_record(result: ForwardValidationResult) -> None:
    if not result.append_required:
        return
    records = _load_ledger(result.ledger_path)
    current_tip = str(records[-1]["record_hash"]) if records else None
    if current_tip != result.expected_previous_hash:
        raise ForwardValidationError("forward ledger changed concurrently; append aborted")
    if any(
        record["forecast_id"] == result.current_record["forecast_id"]
        for record in records
    ):
        return
    updated = [*records, result.current_record]
    result.ledger_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = result.ledger_path.with_suffix(".jsonl.tmp")
    body = "".join(
        json.dumps(record, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
        for record in updated
    )
    temporary.write_text(body, encoding="utf-8")
    temporary.replace(result.ledger_path)
    verified = _load_ledger(result.ledger_path)
    if verified[-1]["record_hash"] != result.current_record["record_hash"]:
        raise ForwardValidationError("forward ledger verification failed after append")


def inspect_forward_ledger(path: Path) -> dict[str, object]:
    """Validate the complete ledger and return a read-only operational projection."""
    records = _load_ledger(path)
    return {
        "status": "verified" if records else "empty",
        "chain_verified": True,
        "records": len(records),
        "chain_tip": records[-1]["record_hash"] if records else None,
        "latest_forecast_id": records[-1]["forecast_id"] if records else None,
        "latest_issued_as_of": records[-1]["issued_as_of"] if records else None,
        "policy": FORWARD_POLICY,
        "investment_ready": False,
        "live_trading": False,
    }


def read_forward_records(path: Path) -> list[dict[str, object]]:
    """Return validated records without exposing mutable ledger-owned objects."""
    return copy.deepcopy(_load_ledger(path))


def _forecast_identity(
    latest_portfolio: dict[str, object],
    *,
    as_of: date,
    data_sha256: str,
    config: ForwardValidationConfig,
) -> dict[str, object]:
    positions = latest_portfolio.get("positions")
    if not isinstance(positions, list) or len(positions) < config.minimum_positions:
        raise ForwardValidationError("latest portfolio has too few positions to register")
    holdings: list[dict[str, object]] = []
    for position in positions:
        if not isinstance(position, dict):
            raise ForwardValidationError("latest portfolio position is invalid")
        symbol = str(position.get("symbol", ""))
        weight = float(position.get("target_weight", 0.0))
        if not symbol or not math.isfinite(weight) or weight <= 0:
            raise ForwardValidationError("forward holdings require positive finite weights")
        if weight > config.maximum_position_weight:
            # Sealing a forecast the paper limits will reject would block every later cycle.
            raise ForwardValidationError(
                f"forward holding {symbol} weighs {weight:.4f}, above the "
                f"{config.maximum_position_weight:.4f} cap; align the strategy max_weight "
                "with the forward and paper limits"
            )
        holdings.append({"symbol": symbol, "target_weight": weight})
    holdings.sort(key=lambda row: str(row["symbol"]))
    if abs(sum(float(row["target_weight"]) for row in holdings) - 1.0) > 1e-9:
        raise ForwardValidationError("forward holding weights must sum to one")
    decision_date = str(latest_portfolio.get("decision_date", ""))
    if not decision_date or date.fromisoformat(decision_date) > as_of:
        raise ForwardValidationError("forward portfolio decision must exist by the as-of date")
    if len(data_sha256) != 64:
        raise ForwardValidationError("forward record requires a full dataset SHA-256")
    return {
        "schema_version": 1,
        "policy": config.policy,
        "issued_as_of": as_of.isoformat(),
        "strategy_id": config.strategy_id,
        "source_decision_date": decision_date,
        "source_data_sha256": data_sha256,
        "horizons_sessions": list(config.horizons_sessions),
        "entry_cost_bps": config.entry_cost_bps,
        "holdings": holdings,
    }


def _forecast_id(identity: dict[str, object]) -> str:
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False)
    suffix = hashlib.sha256(canonical.encode()).hexdigest()[:12]
    return f"forward-{identity['issued_as_of']}-{suffix}"


def _forecast_evidence_fingerprint(identity: dict[str, object]) -> str:
    # One forecast per decision: a refreshed dataset or a 1e-13 weight drift on the same
    # month-end decision is the same prospective bet, not independent evidence.
    content = {
        key: identity[key]
        for key in (
            "schema_version",
            "policy",
            "strategy_id",
            "source_decision_date",
            "horizons_sessions",
            "entry_cost_bps",
        )
    }
    canonical = json.dumps(
        content, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _record_hash(record: dict[str, object]) -> str:
    payload = {key: value for key, value in record.items() if key != "record_hash"}
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _load_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    records: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise ForwardValidationError(f"blank line in forward ledger at {line_number}")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ForwardValidationError(
                f"invalid JSON in forward ledger at line {line_number}"
            ) from exc
        if not isinstance(record, dict):
            raise ForwardValidationError(f"invalid forward record at line {line_number}")
        if record.get("sequence") != line_number:
            raise ForwardValidationError("forward ledger sequence is not contiguous")
        if record.get("previous_record_hash") != previous_hash:
            raise ForwardValidationError("forward ledger chain link is invalid")
        if record.get("record_hash") != _record_hash(record):
            raise ForwardValidationError("forward ledger record hash is invalid")
        if record.get("policy") != FORWARD_POLICY:
            raise ForwardValidationError("forward ledger policy is invalid")
        if record.get("recommendation") is not None or record.get("live_trading") is not False:
            raise ForwardValidationError("forward ledger violates research-only invariants")
        previous_hash = str(record["record_hash"])
        records.append(record)
    if len({record["forecast_id"] for record in records}) != len(records):
        raise ForwardValidationError("forward ledger contains duplicate forecast identifiers")
    return records


def _evaluate_records(
    records: list[dict[str, object]], features: pl.DataFrame, *, as_of: date
) -> pl.DataFrame:
    lookup = {
        (row["date"], row["symbol"]): row["asset_return"]
        for row in features.select("date", "symbol", "asset_return").iter_rows(named=True)
    }
    calendar = sorted(set(features["date"].to_list()))
    rows: list[dict[str, object]] = []
    for record in records:
        issued_as_of = date.fromisoformat(str(record["issued_as_of"]))
        holdings = record["holdings"]
        horizons = record["horizons_sessions"]
        assert isinstance(holdings, list) and isinstance(horizons, list)
        eligible_dates = [day for day in calendar if issued_as_of < day <= as_of]
        portfolio_returns: list[tuple[date, float]] = []
        incomplete_sessions = 0
        for day in eligible_dates:
            observations: list[tuple[float, float]] = []
            for holding in holdings:
                assert isinstance(holding, dict)
                value = lookup.get((day, str(holding["symbol"])))
                if value is None:
                    observations = []
                    break
                observations.append((float(holding["target_weight"]), float(value)))
            if not observations:
                incomplete_sessions += 1
                continue
            daily_return = sum(weight * value for weight, value in observations)
            if not portfolio_returns:
                daily_return -= float(record["entry_cost_bps"]) / 10_000.0
            if not math.isfinite(daily_return) or daily_return <= -1:
                raise ForwardValidationError("forward evaluation produced an invalid return")
            portfolio_returns.append((day, daily_return))
        for horizon in horizons:
            horizon = int(horizon)
            available = min(len(portfolio_returns), horizon)
            sample = portfolio_returns[:available]
            partial_return = _compound([value for _day, value in sample]) if sample else None
            complete = len(portfolio_returns) >= horizon
            realized = (
                _compound([value for _day, value in portfolio_returns[:horizon]])
                if complete
                else None
            )
            rows.append(
                {
                    "forecast_id": record["forecast_id"],
                    "sequence": record["sequence"],
                    "strategy_id": record["strategy_id"],
                    "issued_as_of": issued_as_of,
                    "source_decision_date": date.fromisoformat(
                        str(record["source_decision_date"])
                    ),
                    "horizon_sessions": horizon,
                    "status": "complete" if complete else "pending",
                    "sessions_available": len(portfolio_returns),
                    "sessions_required": horizon,
                    "incomplete_sessions": incomplete_sessions,
                    "evaluation_start_date": sample[0][0] if sample else None,
                    "evaluation_end_date": sample[-1][0] if sample else None,
                    "partial_realized_return": partial_return,
                    "realized_return": realized,
                    "annualized_realized_return": (
                        (1.0 + realized) ** (252.0 / horizon) - 1.0
                        if realized is not None
                        else None
                    ),
                    "entry_cost_bps": record["entry_cost_bps"],
                    "automatic_promotion": None,
                    "recommendation": None,
                }
            )
    return (
        pl.DataFrame(rows, strict=False, infer_schema_length=None)
        if rows
        else _empty_evaluations()
    )


def _empty_evaluations() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            "forecast_id": pl.String,
            "sequence": pl.Int64,
            "strategy_id": pl.String,
            "issued_as_of": pl.Date,
            "source_decision_date": pl.Date,
            "horizon_sessions": pl.Int64,
            "status": pl.String,
            "sessions_available": pl.Int64,
            "sessions_required": pl.Int64,
            "incomplete_sessions": pl.Int64,
            "evaluation_start_date": pl.Date,
            "evaluation_end_date": pl.Date,
            "partial_realized_return": pl.Float64,
            "realized_return": pl.Float64,
            "annualized_realized_return": pl.Float64,
            "entry_cost_bps": pl.Float64,
            "automatic_promotion": pl.String,
            "recommendation": pl.String,
        }
    )


def _compound(values: list[float]) -> float:
    growth = 1.0
    for value in values:
        growth *= 1.0 + value
    return growth - 1.0


def _validate_features(features: pl.DataFrame, *, as_of: date) -> None:
    missing = sorted({"date", "symbol", "asset_return"}.difference(features.columns))
    if missing:
        raise ForwardValidationError(f"forward features are missing columns: {missing}")
    if not features.is_empty() and features["date"].max() > as_of:
        raise ForwardValidationError("forward features exceed the declared as-of cutoff")


def _validate_issued_at(value: datetime, *, as_of: date) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ForwardValidationError("issued_at must be timezone-aware")
    utc_day = value.astimezone(UTC).date()
    if utc_day not in {as_of, as_of + timedelta(days=1)}:
        raise ForwardValidationError(
            "forward records must be issued on their as-of day (allowing the next UTC day)"
        )


def _validate_config(config: ForwardValidationConfig) -> None:
    if config.schema_version != 1:
        raise ForwardValidationError("only forward-validation schema_version 1 is supported")
    if config.policy != FORWARD_POLICY:
        raise ForwardValidationError(f"policy must be {FORWARD_POLICY}")
    if not config.strategy_id:
        raise ForwardValidationError("strategy_id is required")
    if not config.horizons_sessions or tuple(sorted(set(config.horizons_sessions))) != (
        config.horizons_sessions
    ):
        raise ForwardValidationError("horizons_sessions must be unique and increasing")
    if any(value < 5 or value > 504 for value in config.horizons_sessions):
        raise ForwardValidationError("forward horizons must be between 5 and 504 sessions")
    if not 0 <= config.entry_cost_bps <= 100:
        raise ForwardValidationError("entry_cost_bps must be between 0 and 100")
    if not 1 <= config.minimum_positions <= 100:
        raise ForwardValidationError("minimum_positions must be between 1 and 100")
    if not 0 < config.maximum_position_weight <= 1:
        raise ForwardValidationError("maximum_position_weight must be in (0, 1]")
