from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

WORK_QUEUE_POLICY = "proposal_only_no_autonomous_execution"
ALLOWED_SOURCE_KINDS = {
    "operations_alert",
    "daily_task",
    "research_question",
    "shadow_wait",
    "decision_gap",
}
PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}


class ResearchWorkQueueError(RuntimeError):
    """Raised when a safe, source-traceable work queue cannot be produced."""


@dataclass(frozen=True)
class ResearchWorkQueueConfig:
    schema_version: int
    policy: str
    maximum_tasks_per_snapshot: int
    local_llm_batch_limit: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ResearchWorkQueueOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    idempotent_replay: bool


def load_research_work_queue_config(path: Path) -> ResearchWorkQueueConfig:
    expected = {
        "schema_version",
        "policy",
        "maximum_tasks_per_snapshot",
        "local_llm_batch_limit",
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
        config = ResearchWorkQueueConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            maximum_tasks_per_snapshot=int(payload["maximum_tasks_per_snapshot"]),
            local_llm_batch_limit=int(payload["local_llm_batch_limit"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ResearchWorkQueueError(f"invalid work-queue config {path}: {exc}") from exc
    _validate_config(config)
    return config


def update_research_work_queue(
    runtime_root: Path,
    *,
    as_of: date,
    config_path: Path,
    now: datetime | None = None,
) -> ResearchWorkQueueOutcome:
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise ResearchWorkQueueError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    config = load_research_work_queue_config(config_path)
    proposed, sources = _collect_tasks(runtime_root, as_of=as_of)
    ordered = sorted(
        proposed.values(),
        key=lambda task: (
            PRIORITY_RANK[str(task["priority"])],
            str(task.get("ticker") or ""),
            str(task["task_id"]),
        ),
    )
    tasks = ordered[: config.maximum_tasks_per_snapshot]
    source_fingerprint = _hash_json(sources)
    task_fingerprint = _hash_json(tasks)
    config_fingerprint = _hash_json(config.to_dict())
    run_key = _hash_json(
        {
            "as_of": as_of.isoformat(),
            "source_fingerprint": source_fingerprint,
            "task_fingerprint": task_fingerprint,
            "config_fingerprint": config_fingerprint,
        }
    )
    ledger_path = runtime_root / "state" / "research_work_queue.jsonl"
    ledger = _load_ledger(ledger_path)
    existing = next((record for record in ledger if record["run_key"] == run_key), None)
    if existing is not None:
        artifact_dir = runtime_root / str(existing["artifact_dir"])
        summary = _required_json(artifact_dir / "summary.json")
        return ResearchWorkQueueOutcome(
            str(existing["run_id"]),
            artifact_dir,
            {**summary, "idempotent_replay": True},
            True,
        )
    if any(record.get("as_of") == as_of.isoformat() for record in ledger):
        raise ResearchWorkQueueError(
            "a different research work queue already exists for this as-of date"
        )

    counts = {
        priority: sum(task["priority"] == priority for task in tasks)
        for priority in PRIORITY_RANK
    }
    capabilities = {
        capability: sum(task["capability"] == capability for task in tasks)
        for capability in ("human_review", "local_llm_cited_draft", "system_wait")
    }
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": None,
        "status": "complete",
        "policy": config.policy,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        "source_fingerprint": source_fingerprint,
        "task_fingerprint": task_fingerprint,
        "sources": len(sources),
        "tasks_total": len(tasks),
        "tasks_dropped_by_limit": len(ordered) - len(tasks),
        "priority": counts,
        "capabilities": capabilities,
        "local_llm_candidates": capabilities["local_llm_cited_draft"],
        "local_llm_batch_limit": config.local_llm_batch_limit,
        "tasks_executed": 0,
        "automatic_execution": None,
        "code_changes": 0,
        "network_requests": 0,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
        "idempotent_replay": False,
    }
    run_id = f"work-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-{task_fingerprint[:8]}"
    summary["run_id"] = run_id
    audit = _audit(summary, tasks=tasks, config=config)
    artifact_dir = runtime_root / "artifacts" / "work" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "tasks.json", tasks)
    _write_json(artifact_dir / "sources.json", sources)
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
        "tasks_executed": 0,
        "automatic_execution": None,
        "broker_connected": False,
        "orders_sent": 0,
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
        "task_fingerprint": task_fingerprint,
        "artifact_dir": relative_artifact,
        "previous_record_hash": str(ledger[-1]["record_hash"]) if ledger else None,
        "policy": WORK_QUEUE_POLICY,
        "tasks_executed": 0,
        "automatic_execution": None,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    record["record_hash"] = _record_hash(record)
    _commit_ledger(ledger_path, ledger, record)
    return ResearchWorkQueueOutcome(run_id, artifact_dir, summary, False)


def _collect_tasks(
    runtime_root: Path, *, as_of: date
) -> tuple[dict[str, dict[str, object]], list[dict[str, object]]]:
    tasks: dict[str, dict[str, object]] = {}
    sources: list[dict[str, object]] = []

    operations = _latest_eligible(runtime_root / "artifacts" / "operations", as_of, "summary.json")
    if operations is not None:
        alerts_path = operations / "alerts.json"
        alerts = _json_value(alerts_path) if alerts_path.is_file() else []
        _record_source(sources, runtime_root, alerts_path)
        if isinstance(alerts, list):
            for alert in alerts:
                if not isinstance(alert, dict):
                    continue
                severity = str(alert.get("severity", "warning"))
                _add_task(
                    tasks,
                    source_kind="operations_alert",
                    source_path=alerts_path,
                    runtime_root=runtime_root,
                    ticker=None,
                    priority="high" if severity == "critical" else "medium",
                    title=str(alert.get("message", "Review an operational alert")),
                    detail=str(alert.get("action", "Inspect the source artifact.")),
                    capability="human_review",
                )

    daily = _latest_eligible(runtime_root / "artifacts" / "daily", as_of, "daily.json")
    if daily is not None:
        tasks_path = daily / "tasks.json"
        raw_tasks = _json_value(tasks_path) if tasks_path.is_file() else []
        _record_source(sources, runtime_root, tasks_path)
        if isinstance(raw_tasks, list):
            for item in raw_tasks:
                if not isinstance(item, dict):
                    continue
                priority = str(item.get("priority", "medium"))
                _add_task(
                    tasks,
                    source_kind="daily_task",
                    source_path=tasks_path,
                    runtime_root=runtime_root,
                    ticker=str(item.get("ticker")) if item.get("ticker") else None,
                    priority=priority if priority in PRIORITY_RANK else "medium",
                    title=str(item.get("task", "Review a daily research task")),
                    detail="Resolve the source-traceable daily gap and rerun research.",
                    capability="human_review",
                )

    research_root = runtime_root / "artifacts" / "research"
    if research_root.is_dir():
        for ticker_root in sorted(path for path in research_root.iterdir() if path.is_dir()):
            research = _latest_eligible(ticker_root, as_of, "summary.json")
            if research is None:
                continue
            summary_path = research / "summary.json"
            payload = _required_json(summary_path)
            _record_source(sources, runtime_root, summary_path)
            questions = payload.get("open_questions", [])
            if not isinstance(questions, list):
                continue
            for question in questions:
                text = " ".join(str(question).split())
                if not text:
                    continue
                _add_task(
                    tasks,
                    source_kind="research_question",
                    source_path=summary_path,
                    runtime_root=runtime_root,
                    ticker=str(payload.get("ticker") or ticker_root.name),
                    priority="medium",
                    title=text,
                    detail=(
                        "Prepare a cited draft from stored SEC fragments; human review is required."
                    ),
                    capability="local_llm_cited_draft",
                    evidence_path=(research / "evidence.csv"),
                )

    shadow = _latest_eligible(runtime_root / "artifacts" / "shadow", as_of, "summary.json")
    if shadow is not None:
        summary_path = shadow / "summary.json"
        payload = _required_json(summary_path)
        _record_source(sources, runtime_root, summary_path)
        waiting = int(payload.get("awaiting_entry_accounts", 0))
        if waiting:
            _add_task(
                tasks,
                source_kind="shadow_wait",
                source_path=summary_path,
                runtime_root=runtime_root,
                ticker=None,
                priority="low",
                title=f"Wait for a future market session for {waiting} shadow account(s)",
                detail="Rerun only after newer stored market data exists; do not fabricate fills.",
                capability="system_wait",
            )

    decisions = _latest_eligible(runtime_root / "artifacts" / "decisions", as_of, "summary.json")
    if decisions is not None:
        summary_path = decisions / "summary.json"
        payload = _required_json(summary_path)
        _record_source(sources, runtime_root, summary_path)
        if int(payload.get("hypotheses_total", 0)) == 0:
            _add_task(
                tasks,
                source_kind="decision_gap",
                source_path=summary_path,
                runtime_root=runtime_root,
                ticker=None,
                priority="medium",
                title="Define the first measurable human hypothesis with a prior probability",
                detail="Use a source-traceable metric, deadline and explicit confidence.",
                capability="human_review",
            )
    return tasks, sorted(sources, key=lambda source: str(source["artifact"]))


def _add_task(
    tasks: dict[str, dict[str, object]],
    *,
    source_kind: str,
    source_path: Path,
    runtime_root: Path,
    ticker: str | None,
    priority: str,
    title: str,
    detail: str,
    capability: str,
    evidence_path: Path | None = None,
) -> None:
    normalized_title = " ".join(title.split())[:500]
    identity = _hash_json(
        {
            "source_kind": source_kind,
            "ticker": ticker,
            "title": normalized_title.casefold(),
        }
    )
    task_id = f"task-{identity[:20]}"
    if task_id in tasks:
        return
    tasks[task_id] = {
        "task_id": task_id,
        "status": "waiting_external" if capability == "system_wait" else "proposed",
        "priority": priority,
        "source_kind": source_kind,
        "source_artifact": source_path.relative_to(runtime_root).as_posix(),
        "source_sha256": _file_sha256(source_path),
        "ticker": ticker,
        "title": normalized_title,
        "detail": detail,
        "capability": capability,
        "delegable_to_local_model": capability == "local_llm_cited_draft",
        "human_review_required": True,
        "automatic_execution": False,
        "network_allowed": False,
        "code_changes_allowed": False,
        "broker_access_allowed": False,
        "orders_allowed": False,
        "recommendation": None,
    }
    if evidence_path is not None and evidence_path.is_file():
        tasks[task_id]["evidence_artifact"] = evidence_path.relative_to(runtime_root).as_posix()
        tasks[task_id]["evidence_sha256"] = _file_sha256(evidence_path)


def _latest_eligible(root: Path, as_of: date, filename: str) -> Path | None:
    if not root.is_dir():
        return None
    for directory in sorted((path for path in root.iterdir() if path.is_dir()), reverse=True):
        path = directory / filename
        if not path.is_file():
            continue
        payload = _required_json(path)
        nested = payload.get("summary") if isinstance(payload.get("summary"), dict) else payload
        source_as_of = nested.get("as_of") if isinstance(nested, dict) else None
        try:
            source_date = date.fromisoformat(str(source_as_of)) if source_as_of else None
        except ValueError as exc:
            raise ResearchWorkQueueError(
                f"source artifact has an invalid as_of date: {path}"
            ) from exc
        if source_date is None or source_date <= as_of:
            return directory
    return None


def _record_source(sources: list[dict[str, object]], runtime_root: Path, path: Path) -> None:
    if not path.is_file():
        return
    candidate = {
        "artifact": path.relative_to(runtime_root).as_posix(),
        "sha256": _file_sha256(path),
    }
    if candidate not in sources:
        sources.append(candidate)


def _audit(
    summary: dict[str, object],
    *,
    tasks: list[dict[str, object]],
    config: ResearchWorkQueueConfig,
) -> dict[str, object]:
    checks = [
        _check("proposal_only_policy", summary["policy"] == WORK_QUEUE_POLICY),
        _check("task_limit_respected", len(tasks) <= config.maximum_tasks_per_snapshot),
        _check("task_ids_unique", len({task["task_id"] for task in tasks}) == len(tasks)),
        _check(
            "sources_allow_listed",
            all(task["source_kind"] in ALLOWED_SOURCE_KINDS for task in tasks),
        ),
        _check("automatic_execution_absent", summary["automatic_execution"] is None),
        _check("tasks_not_executed", summary["tasks_executed"] == 0),
        _check("network_unused", summary["network_requests"] == 0),
        _check("code_unchanged", summary["code_changes"] == 0),
        _check("broker_disconnected", summary["broker_connected"] is False),
        _check("orders_absent", summary["orders_sent"] == 0),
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


def _validate_config(config: ResearchWorkQueueConfig) -> None:
    if config.schema_version != 1 or config.policy != WORK_QUEUE_POLICY:
        raise ResearchWorkQueueError("unsupported work-queue schema or policy")
    if not 1 <= config.maximum_tasks_per_snapshot <= 1_000:
        raise ResearchWorkQueueError("maximum_tasks_per_snapshot must be between 1 and 1000")
    if not 0 <= config.local_llm_batch_limit <= config.maximum_tasks_per_snapshot:
        raise ResearchWorkQueueError("local_llm_batch_limit exceeds the task limit")


def _load_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    records: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise ResearchWorkQueueError(f"blank line in work ledger at {line_number}")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ResearchWorkQueueError(f"invalid work ledger JSON at {line_number}") from exc
        if not isinstance(record, dict) or record.get("sequence") != line_number:
            raise ResearchWorkQueueError("work ledger sequence is not contiguous")
        if record.get("previous_record_hash") != previous_hash:
            raise ResearchWorkQueueError("work ledger chain link is invalid")
        if record.get("record_hash") != _record_hash(record):
            raise ResearchWorkQueueError("work ledger record hash is invalid")
        if (
            record.get("policy") != WORK_QUEUE_POLICY
            or record.get("tasks_executed") != 0
            or record.get("automatic_execution") is not None
            or record.get("orders_sent") != 0
            or record.get("live_trading") is not False
        ):
            raise ResearchWorkQueueError("work ledger violates proposal-only invariants")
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
        raise ResearchWorkQueueError("work ledger changed concurrently; append aborted")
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
        raise ResearchWorkQueueError("work ledger verification failed after append")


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


def _json_value(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResearchWorkQueueError(f"cannot read work source {path.name}: {exc}") from exc


def _required_json(path: Path) -> dict[str, object]:
    payload = _json_value(path)
    if not isinstance(payload, dict):
        raise ResearchWorkQueueError(f"work source {path.name} must contain an object")
    return payload


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def _check(check_id: str, passed: bool) -> dict[str, object]:
    return {"id": check_id, "passed": bool(passed), "blocking": True}
