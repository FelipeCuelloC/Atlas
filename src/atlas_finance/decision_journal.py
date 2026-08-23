from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.storage import Warehouse

DECISION_POLICY = "human_forecast_scorekeeping_no_recommendation"


class DecisionJournalError(RuntimeError):
    """Raised when the decision journal cannot be updated without rewriting evidence."""


@dataclass(frozen=True)
class DecisionJournalConfig:
    schema_version: int
    policy: str
    calibration_bin_edges: tuple[float, ...]
    minimum_scored_resolutions: int

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["calibration_bin_edges"] = list(self.calibration_bin_edges)
        return payload


@dataclass(frozen=True)
class DecisionJournalOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    idempotent_replay: bool


def load_decision_journal_config(path: Path) -> DecisionJournalConfig:
    expected = {
        "schema_version",
        "policy",
        "calibration_bin_edges",
        "minimum_scored_resolutions",
    }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise TypeError("root must be an object")
        unknown = set(payload) - expected
        missing = expected - set(payload)
        if unknown:
            raise ValueError(f"unknown fields: {', '.join(sorted(unknown))}")
        if missing:
            raise ValueError(f"missing fields: {', '.join(sorted(missing))}")
        raw_edges = payload["calibration_bin_edges"]
        if not isinstance(raw_edges, list):
            raise TypeError("calibration_bin_edges must be an array")
        config = DecisionJournalConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            calibration_bin_edges=tuple(float(value) for value in raw_edges),
            minimum_scored_resolutions=int(payload["minimum_scored_resolutions"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise DecisionJournalError(f"invalid decision-journal config {path}: {exc}") from exc
    _validate_config(config)
    return config


def update_decision_journal(
    runtime_root: Path,
    *,
    as_of: date,
    config_path: Path,
    now: datetime | None = None,
) -> DecisionJournalOutcome:
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise DecisionJournalError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    config = load_decision_journal_config(config_path)
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    if not warehouse_path.is_file():
        raise DecisionJournalError("the analytical warehouse is unavailable")
    warehouse = Warehouse(warehouse_path)
    theses = warehouse.latest_theses(as_of=as_of.isoformat())
    hypotheses = _journal_hypotheses(theses, as_of=as_of)
    source_fingerprint = _hash_json(hypotheses)
    config_fingerprint = _hash_json(config.to_dict())
    run_key = _hash_json(
        {
            "as_of": as_of.isoformat(),
            "source_fingerprint": source_fingerprint,
            "config_fingerprint": config_fingerprint,
        }
    )
    ledger_path = runtime_root / "state" / "decision_journal.jsonl"
    ledger = _load_ledger(ledger_path)
    existing = next((record for record in ledger if record["run_key"] == run_key), None)
    if existing is not None:
        artifact_dir = runtime_root / str(existing["artifact_dir"])
        summary = _required_json(artifact_dir / "summary.json")
        return DecisionJournalOutcome(
            run_id=str(existing["run_id"]),
            artifact_dir=artifact_dir,
            summary={**summary, "idempotent_replay": True},
            idempotent_replay=True,
        )
    if any(record.get("as_of") == as_of.isoformat() for record in ledger):
        raise DecisionJournalError(
            "a different decision-journal snapshot already exists for this as-of date"
        )

    calibration = _calibration(hypotheses, config=config)
    summary = _summary(
        hypotheses,
        calibration=calibration,
        as_of=as_of,
        observed_at=observed_at,
        source_fingerprint=source_fingerprint,
        config=config,
    )
    run_id = (
        f"decisions-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-"
        f"{source_fingerprint[:8]}"
    )
    summary["run_id"] = run_id
    audit = _audit(summary, hypotheses=hypotheses, calibration=calibration)
    artifact_dir = runtime_root / "artifacts" / "decisions" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "hypotheses.json", hypotheses)
    _write_json(artifact_dir / "calibration.json", calibration)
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
        "research_only": True,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "manifest.json", manifest)

    relative_artifact = artifact_dir.relative_to(runtime_root).as_posix()
    record: dict[str, object] = {
        "schema_version": 1,
        "sequence": len(ledger) + 1,
        "run_id": run_id,
        "run_key": run_key,
        "as_of": as_of.isoformat(),
        "source_fingerprint": source_fingerprint,
        "config_fingerprint": config_fingerprint,
        "artifact_dir": relative_artifact,
        "previous_record_hash": str(ledger[-1]["record_hash"]) if ledger else None,
        "policy": DECISION_POLICY,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    record["record_hash"] = _record_hash(record)
    _commit_ledger(ledger_path, ledger, record)
    return DecisionJournalOutcome(run_id, artifact_dir, summary, False)


def _journal_hypotheses(
    theses: list[dict[str, object]], *, as_of: date
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    identifiers: set[str] = set()
    for thesis in theses:
        ticker = str(thesis.get("ticker", "")).upper()
        thesis_as_of = _required_date(thesis.get("as_of"), "thesis as_of")
        if not ticker or thesis_as_of > as_of:
            raise DecisionJournalError("decision journal received a future or invalid thesis")
        raw_hypotheses = thesis.get("hypotheses", [])
        if not isinstance(raw_hypotheses, list):
            raise DecisionJournalError("thesis hypotheses must be an array")
        for raw in raw_hypotheses:
            if not isinstance(raw, dict):
                raise DecisionJournalError("hypothesis must be an object")
            hypothesis_id = str(raw.get("hypothesis_id", ""))
            if not hypothesis_id or hypothesis_id in identifiers:
                raise DecisionJournalError("hypothesis identifiers must be present and unique")
            identifiers.add(hypothesis_id)
            created_as_of = _required_date(raw.get("created_as_of"), "created_as_of")
            if created_as_of > as_of:
                raise DecisionJournalError("future hypotheses cannot enter the journal")
            deadline = _required_date(raw.get("deadline"), "deadline")
            last_evaluated = _optional_date(raw.get("last_evaluated_as_of"))
            if last_evaluated is not None and last_evaluated > as_of:
                raise DecisionJournalError("future hypothesis evaluations cannot enter the journal")
            status = str(raw.get("status", "needs_definition"))
            if status not in {"open", "met", "not_met", "needs_definition"}:
                raise DecisionJournalError(f"unsupported hypothesis status: {status}")
            probability = _probability(raw.get("confidence_probability"))
            evidence = raw.get("evidence_ids", [])
            if not isinstance(evidence, list):
                raise DecisionJournalError("hypothesis evidence_ids must be an array")
            evidence_ids = sorted({str(value) for value in evidence if str(value)})
            resolved = status in {"met", "not_met"}
            outcome = 1 if status == "met" else 0 if status == "not_met" else None
            evidence_complete = not resolved or bool(evidence_ids)
            scorable = bool(resolved and probability is not None and evidence_complete)
            brier = (probability - outcome) ** 2 if scorable else None
            log_loss = (
                -(outcome * math.log(probability) + (1 - outcome) * math.log(1 - probability))
                if scorable
                else None
            )
            rows.append(
                {
                    "hypothesis_id": hypothesis_id,
                    "ticker": ticker,
                    "thesis_id": thesis.get("thesis_id"),
                    "thesis_version": thesis.get("version"),
                    "statement": raw.get("statement"),
                    "metric_id": raw.get("metric_id"),
                    "operator": raw.get("operator"),
                    "threshold": raw.get("threshold"),
                    "created_as_of": created_as_of.isoformat(),
                    "deadline": deadline.isoformat(),
                    "last_evaluated_as_of": (
                        last_evaluated.isoformat() if last_evaluated is not None else None
                    ),
                    "status": status,
                    "confidence_probability": probability,
                    "confidence_source": raw.get("confidence_source"),
                    "outcome": outcome,
                    "scorable": scorable,
                    "brier_score": brier,
                    "log_loss": log_loss,
                    "observed_value": raw.get("observed_value"),
                    "observed_units": raw.get("observed_units"),
                    "observed_period": raw.get("observed_period"),
                    "evidence_ids": evidence_ids,
                    "evidence_complete": evidence_complete,
                    "evaluation": raw.get("evaluation"),
                    "recommendation": None,
                    "investment_ready": False,
                    "live_trading": False,
                }
            )
    return sorted(rows, key=lambda row: (str(row["ticker"]), str(row["hypothesis_id"])))


def _calibration(
    hypotheses: list[dict[str, object]], *, config: DecisionJournalConfig
) -> dict[str, object]:
    scored = [row for row in hypotheses if row["scorable"] is True]
    bins: list[dict[str, object]] = []
    for index, (lower, upper) in enumerate(
        zip(config.calibration_bin_edges, config.calibration_bin_edges[1:], strict=False)
    ):
        members = [
            row
            for row in scored
            if lower <= float(row["confidence_probability"])
            and (
                float(row["confidence_probability"]) <= upper
                if index == len(config.calibration_bin_edges) - 2
                else float(row["confidence_probability"]) < upper
            )
        ]
        bins.append(
            {
                "lower": lower,
                "upper": upper,
                "count": len(members),
                "mean_confidence": _mean(members, "confidence_probability"),
                "observed_frequency": _mean(members, "outcome"),
                "mean_brier_score": _mean(members, "brier_score"),
            }
        )
    return {
        "schema_version": 1,
        "scored_resolutions": len(scored),
        "minimum_scored_resolutions": config.minimum_scored_resolutions,
        "sample_threshold_met": len(scored) >= config.minimum_scored_resolutions,
        "mean_brier_score": _mean(scored, "brier_score"),
        "mean_log_loss": _mean(scored, "log_loss"),
        "observed_hit_rate": _mean(scored, "outcome"),
        "mean_confidence": _mean(scored, "confidence_probability"),
        "bins": bins,
        "calibration_claim": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def _summary(
    hypotheses: list[dict[str, object]],
    *,
    calibration: dict[str, object],
    as_of: date,
    observed_at: datetime,
    source_fingerprint: str,
    config: DecisionJournalConfig,
) -> dict[str, object]:
    counts = {
        status: sum(row["status"] == status for row in hypotheses)
        for status in ("open", "met", "not_met", "needs_definition")
    }
    resolved = counts["met"] + counts["not_met"]
    scored = int(calibration["scored_resolutions"])
    return {
        "schema_version": 1,
        "run_id": None,
        "status": "complete",
        "policy": config.policy,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        "source_fingerprint": source_fingerprint,
        "hypotheses_total": len(hypotheses),
        "open_hypotheses": counts["open"],
        "resolved_hypotheses": resolved,
        "met_hypotheses": counts["met"],
        "not_met_hypotheses": counts["not_met"],
        "needs_definition": counts["needs_definition"],
        "scored_resolutions": scored,
        "unscored_resolutions": resolved - scored,
        "sample_status": (
            "descriptive_sample_available"
            if calibration["sample_threshold_met"]
            else "insufficient_resolved_sample"
        ),
        "minimum_scored_resolutions": config.minimum_scored_resolutions,
        "mean_brier_score": calibration["mean_brier_score"],
        "mean_log_loss": calibration["mean_log_loss"],
        "observed_hit_rate": calibration["observed_hit_rate"],
        "mean_confidence": calibration["mean_confidence"],
        "idempotent_replay": False,
        "human_forecasts_only": True,
        "calibration_claim": None,
        "automatic_conclusion": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def _audit(
    summary: dict[str, object],
    *,
    hypotheses: list[dict[str, object]],
    calibration: dict[str, object],
) -> dict[str, object]:
    scored = [row for row in hypotheses if row["scorable"] is True]
    checks = [
        _check("policy_is_scorekeeping_only", summary["policy"] == DECISION_POLICY),
        _check("scores_only_resolved", all(row["outcome"] in {0, 1} for row in scored)),
        _check(
            "scores_require_probability",
            all(row["confidence_probability"] is not None for row in scored),
        ),
        _check("scores_require_evidence", all(row["evidence_complete"] is True for row in scored)),
        _check(
            "score_count_reconciles",
            calibration["scored_resolutions"] == len(scored),
        ),
        _check("calibration_claim_absent", calibration["calibration_claim"] is None),
        _check("automatic_conclusion_absent", summary["automatic_conclusion"] is None),
        _check("recommendation_absent", summary["recommendation"] is None),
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


def _validate_config(config: DecisionJournalConfig) -> None:
    if config.schema_version != 1 or config.policy != DECISION_POLICY:
        raise DecisionJournalError("unsupported decision-journal schema or policy")
    edges = config.calibration_bin_edges
    if len(edges) < 3 or edges[0] != 0.0 or edges[-1] != 1.0:
        raise DecisionJournalError("calibration bins must span 0.0 through 1.0")
    if any(not math.isfinite(value) for value in edges) or any(
        right <= left for left, right in zip(edges, edges[1:], strict=False)
    ):
        raise DecisionJournalError("calibration bin edges must be finite and increasing")
    if config.minimum_scored_resolutions < 1:
        raise DecisionJournalError("minimum_scored_resolutions must be positive")


def _probability(value: object) -> float | None:
    if value is None:
        return None
    try:
        probability = float(value)
    except (TypeError, ValueError) as exc:
        raise DecisionJournalError("confidence probability must be numeric") from exc
    if not math.isfinite(probability) or not 0.01 <= probability <= 0.99:
        raise DecisionJournalError("confidence probability must be between 0.01 and 0.99")
    return probability


def _required_date(value: object, label: str) -> date:
    parsed = _optional_date(value)
    if parsed is None:
        raise DecisionJournalError(f"{label} must be an ISO date")
    return parsed


def _optional_date(value: object) -> date | None:
    if value in {None, ""}:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise DecisionJournalError(f"invalid ISO date: {value}") from exc


def _mean(rows: list[dict[str, object]], key: str) -> float | None:
    if not rows:
        return None
    return sum(float(row[key]) for row in rows) / len(rows)


def _load_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    records: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise DecisionJournalError(f"blank line in decision ledger at {line_number}")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DecisionJournalError(f"invalid decision ledger JSON at {line_number}") from exc
        if not isinstance(record, dict) or record.get("sequence") != line_number:
            raise DecisionJournalError("decision ledger sequence is not contiguous")
        if record.get("previous_record_hash") != previous_hash:
            raise DecisionJournalError("decision ledger chain link is invalid")
        if record.get("record_hash") != _record_hash(record):
            raise DecisionJournalError("decision ledger record hash is invalid")
        if record.get("policy") != DECISION_POLICY:
            raise DecisionJournalError("decision ledger policy is invalid")
        if (
            record.get("recommendation") is not None
            or record.get("investment_ready") is not False
            or record.get("live_trading") is not False
        ):
            raise DecisionJournalError("decision ledger violates research-only invariants")
        previous_hash = str(record["record_hash"])
        records.append(record)
    return records


def _commit_ledger(
    path: Path,
    previous: list[dict[str, object]],
    record: dict[str, object],
) -> None:
    current = _load_ledger(path)
    expected_tip = str(previous[-1]["record_hash"]) if previous else None
    current_tip = str(current[-1]["record_hash"]) if current else None
    if current_tip != expected_tip:
        raise DecisionJournalError("decision ledger changed concurrently; append aborted")
    updated = [*current, record]
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".jsonl.tmp")
    temporary.write_text(
        "".join(
            json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
            for item in updated
        ),
        encoding="utf-8",
    )
    temporary.replace(path)
    verified = _load_ledger(path)
    if len(verified) != len(updated) or verified[-1]["record_hash"] != record["record_hash"]:
        raise DecisionJournalError("decision ledger verification failed after append")


def _record_hash(record: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in record.items() if key != "record_hash"})


def _hash_json(value: object) -> str:
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def _required_json(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DecisionJournalError(f"cannot read decision artifact {path.name}: {exc}") from exc
    if not isinstance(payload, dict):
        raise DecisionJournalError(f"decision artifact {path.name} must contain an object")
    return payload


def _check(check_id: str, passed: bool) -> dict[str, object]:
    return {"id": check_id, "passed": bool(passed), "blocking": True}
