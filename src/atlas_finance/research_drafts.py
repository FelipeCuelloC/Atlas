from __future__ import annotations

import csv
import hashlib
import json
import re
import urllib.parse
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.documents import EvidenceFragment
from atlas_finance.evidence_relevance import select_relevant_evidence
from atlas_finance.ollama_worker import (
    OllamaTransport,
    OllamaWorkerError,
    draft_evidence_brief,
)

DRAFT_POLICY = "local_cited_drafts_human_review_only"
PREFLIGHT_POLICY = "deterministic_evidence_relevance_preflight_only"
MAX_ATTEMPTS_PER_QUEUE = 2
QUEUE_POLICY = "proposal_only_no_autonomous_execution"
QUEUE_RUN_PATTERN = re.compile(r"work-[0-9TZ-]{20,40}-[a-f0-9]{8}")
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


class ResearchDraftError(RuntimeError):
    """Raised when a local cited-draft batch cannot proceed safely."""


@dataclass(frozen=True)
class ResearchDraftConfig:
    schema_version: int
    policy: str
    model: str
    endpoint: str
    maximum_drafts_per_run: int
    maximum_fragments_per_draft: int
    fragment_character_limit: int
    request_timeout_seconds: int
    minimum_relevance_score: int
    minimum_question_term_coverage: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ResearchDraftOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    idempotent_replay: bool


def load_research_draft_config(path: Path) -> ResearchDraftConfig:
    expected = {
        "schema_version",
        "policy",
        "model",
        "endpoint",
        "maximum_drafts_per_run",
        "maximum_fragments_per_draft",
        "fragment_character_limit",
        "request_timeout_seconds",
        "minimum_relevance_score",
        "minimum_question_term_coverage",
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
        config = ResearchDraftConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            model=str(payload["model"]),
            endpoint=str(payload["endpoint"]),
            maximum_drafts_per_run=int(payload["maximum_drafts_per_run"]),
            maximum_fragments_per_draft=int(payload["maximum_fragments_per_draft"]),
            fragment_character_limit=int(payload["fragment_character_limit"]),
            request_timeout_seconds=int(payload["request_timeout_seconds"]),
            minimum_relevance_score=int(payload["minimum_relevance_score"]),
            minimum_question_term_coverage=float(payload["minimum_question_term_coverage"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ResearchDraftError(f"invalid research-draft config {path}: {exc}") from exc
    _validate_config(config)
    return config


def select_delegable_tasks(
    tasks: list[dict[str, object]], limit: int
) -> list[dict[str, object]]:
    if not 0 <= limit <= 100:
        raise ResearchDraftError("draft selection limit must be between 0 and 100")
    if limit == 0:
        return []
    selected: list[dict[str, object]] = []
    for task in tasks:
        if (
            task.get("capability") == "local_llm_cited_draft"
            and task.get("delegable_to_local_model") is True
            and task.get("human_review_required") is True
            and task.get("automatic_execution") is False
        ):
            selected.append(dict(task))
            if len(selected) == limit:
                break
    return selected


def plan_delegable_tasks(
    tasks: list[dict[str, object]],
    packages: list[dict[str, object]],
    limit: int,
) -> tuple[list[dict[str, object]], list[dict[str, object]], list[dict[str, object]]]:
    """Choose a relevance-ready, ticker-diverse batch and annotate every candidate."""
    if len(tasks) != len(packages):
        raise ResearchDraftError("draft planner task and evidence counts differ")
    if not 0 <= limit <= 20:
        raise ResearchDraftError("draft planner limit must be between 0 and 20")
    ranked = sorted(
        (
            index
            for index, package in enumerate(packages)
            if package["relevance"]["status"] == "adequate"
        ),
        key=lambda index: (
            PRIORITY_ORDER.get(str(tasks[index].get("priority")), 3),
            -float(packages[index]["relevance"]["question_term_coverage"]),
            -int(packages[index]["relevance"]["best_score"]),
            index,
        ),
    )
    chosen: list[int] = []
    seen_tickers: set[str] = set()
    seen_families: set[str] = set()
    for index in ranked:
        ticker = str(tasks[index].get("ticker") or "")
        family = "|".join(str(term) for term in packages[index]["relevance"]["question_terms"])
        if ticker in seen_tickers or family in seen_families:
            continue
        chosen.append(index)
        seen_tickers.add(ticker)
        seen_families.add(family)
        if len(chosen) == limit:
            break
    if len(chosen) < limit:
        for index in ranked:
            ticker = str(tasks[index].get("ticker") or "")
            if index in chosen or ticker in seen_tickers:
                continue
            chosen.append(index)
            seen_tickers.add(ticker)
            if len(chosen) == limit:
                break
    if len(chosen) < limit:
        chosen.extend(index for index in ranked if index not in chosen)
    chosen = chosen[:limit]
    rank_by_index = {index: rank for rank, index in enumerate(ranked, start=1)}
    position_by_index = {index: rank for rank, index in enumerate(chosen, start=1)}
    annotated: list[dict[str, object]] = []
    for index, (task, package) in enumerate(zip(tasks, packages, strict=True)):
        relevance_status = str(package["relevance"]["status"])
        question_family = "|".join(
            str(term) for term in package["relevance"]["question_terms"]
        )
        if index in position_by_index:
            status = "planned"
        elif relevance_status == "adequate":
            status = "ready_not_selected"
        else:
            status = "blocked_relevance"
        annotated.append(
            {
                **package,
                "planning": {
                    "policy": "priority_relevance_ticker_question_diversity_v1",
                    "status": status,
                    "priority": task.get("priority"),
                    "candidate_rank": rank_by_index.get(index),
                    "planned_batch_position": position_by_index.get(index),
                    "diversity_key": task.get("ticker"),
                    "question_family": question_family,
                },
            }
        )
    return (
        [dict(tasks[index]) for index in chosen],
        [annotated[index] for index in chosen],
        annotated,
    )


def _prepare_evidence_plan(
    runtime_root: Path,
    *,
    queue_tasks: list[dict[str, object]],
    as_of: date,
    config: ResearchDraftConfig,
) -> tuple[list[dict[str, object]], list[dict[str, object]], list[dict[str, object]]]:
    candidates = select_delegable_tasks(queue_tasks, 100)
    candidate_packages = [
        _evidence_package(
            runtime_root,
            task=task,
            as_of=as_of,
            maximum_fragments=config.maximum_fragments_per_draft,
            minimum_relevance_score=config.minimum_relevance_score,
            minimum_question_term_coverage=config.minimum_question_term_coverage,
            fail_on_insufficient_relevance=False,
        )
        for task in candidates
    ]
    return plan_delegable_tasks(
        candidates,
        candidate_packages,
        config.maximum_drafts_per_run,
    )


def update_research_drafts(
    runtime_root: Path,
    *,
    as_of: date,
    config_path: Path,
    work_run_id: str | None = None,
    now: datetime | None = None,
    transport: OllamaTransport | None = None,
) -> ResearchDraftOutcome:
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise ResearchDraftError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    config = load_research_draft_config(config_path)
    queue_dir = _queue_directory(runtime_root, as_of=as_of, run_id=work_run_id)
    queue_summary = _required_json(queue_dir / "summary.json")
    queue_tasks = _required_json_list(queue_dir / "tasks.json")
    if queue_summary.get("policy") != QUEUE_POLICY:
        raise ResearchDraftError("work queue does not satisfy the proposal-only policy")
    queue_as_of = _iso_date(queue_summary.get("as_of"), "work queue as_of")
    if queue_as_of > as_of:
        raise ResearchDraftError("future work queue cannot enter a historical draft batch")
    selected, packages, candidate_packages = _prepare_evidence_plan(
        runtime_root,
        queue_tasks=queue_tasks,
        as_of=as_of,
        config=config,
    )
    if config.maximum_drafts_per_run > 0 and candidate_packages and not selected:
        raise ResearchDraftError("no candidate passed the deterministic evidence relevance gate")
    candidate_plan_fingerprint = _hash_json(_candidate_plan(candidate_packages))
    input_fingerprint = _hash_json(
        {
            "as_of": as_of.isoformat(),
            "queue_run_id": queue_dir.name,
            "queue_task_fingerprint": queue_summary.get("task_fingerprint"),
            "config": config.to_dict(),
            "candidate_plan_fingerprint": candidate_plan_fingerprint,
            "packages": [
                {
                    "task_id": package["task_id"],
                    "source_summary_sha256": package["source_summary_sha256"],
                    "evidence_sha256": package["evidence_sha256"],
                    "fragment_ids": package["fragment_ids"],
                    "relevance": package["relevance"],
                }
                for package in packages
            ],
        }
    )
    run_key = _hash_json(
        {
            "schema_version": 1,
            "queue_run_id": queue_dir.name,
            "input_fingerprint": input_fingerprint,
        }
    )
    ledger_path = runtime_root / "state" / "research_drafts.jsonl"
    ledger = _load_ledger(ledger_path)
    existing = next((record for record in ledger if record.get("run_key") == run_key), None)
    if existing is not None:
        artifact_dir = runtime_root / str(existing["artifact_dir"])
        summary = _required_json(artifact_dir / "summary.json")
        return ResearchDraftOutcome(
            str(existing["run_id"]),
            artifact_dir,
            {**summary, "idempotent_replay": True},
            True,
        )
    previous_attempts = [
        record for record in ledger if record.get("queue_run_id") == queue_dir.name
    ]
    if previous_attempts:
        if len(previous_attempts) >= MAX_ATTEMPTS_PER_QUEUE:
            raise ResearchDraftError("maximum draft attempts reached for this work queue")
        if any(int(record.get("drafts_created", 0)) > 0 for record in previous_attempts):
            raise ResearchDraftError("a successful draft batch already exists for this work queue")
    attempt_number = len(previous_attempts) + 1

    drafts: list[dict[str, object]] = []
    errors: list[dict[str, object]] = []
    for task, package in zip(selected, packages, strict=True):
        fragments = tuple(_fragment_from_dict(item) for item in package["fragments"])
        try:
            draft = draft_evidence_brief(
                ticker=str(task["ticker"]),
                fragments=fragments,
                model=config.model,
                research_question=str(task["title"]),
                endpoint=config.endpoint,
                timeout=float(config.request_timeout_seconds),
                maximum_fragments=config.maximum_fragments_per_draft,
                fragment_character_limit=config.fragment_character_limit,
                transport=transport,
            )
        except OllamaWorkerError as exc:
            errors.append(
                {
                    "task_id": task["task_id"],
                    "ticker": task.get("ticker"),
                    "status": "draft_rejected",
                    "error": str(exc),
                    "retry_automatically": False,
                    "human_review_required": True,
                }
            )
            continue
        payload = asdict(draft)
        payload.update(
            {
                "task_id": task["task_id"],
                "research_question": task["title"],
                "queue_run_id": queue_dir.name,
                "source_artifact": task["source_artifact"],
                "source_summary_sha256": package["source_summary_sha256"],
                "evidence_artifact": package["evidence_artifact"],
                "evidence_sha256": package["evidence_sha256"],
                "evidence_binding_status": package["evidence_binding_status"],
                "evidence_relevance": package["relevance"],
                "input_fingerprint": _hash_json(package),
                "review_status": "pending_human_review",
                "human_review_required": True,
                "accepted": False,
                "work_task_completed": False,
                "automatic_execution": False,
                "recommendation": None,
                "investment_ready": False,
                "live_trading": False,
            }
        )
        drafts.append(payload)

    status = "complete" if not errors else "partial"
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": None,
        "status": status,
        "policy": config.policy,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        "queue_run_id": queue_dir.name,
        "attempt_number": attempt_number,
        "maximum_attempts_per_queue": MAX_ATTEMPTS_PER_QUEUE,
        "input_fingerprint": input_fingerprint,
        "candidate_plan_fingerprint": candidate_plan_fingerprint,
        "model": config.model,
        "endpoint_scope": "loopback_only",
        "delegable_tasks_available": sum(
            task.get("capability") == "local_llm_cited_draft" for task in queue_tasks
        ),
        "tasks_selected": len(selected),
        "evidence_candidates_inspected": len(candidate_packages),
        "evidence_candidates_ready": sum(
            package["relevance"]["status"] == "adequate"
            for package in candidate_packages
        ),
        "model_requests": len(selected),
        "drafts_created": len(drafts),
        "drafts_rejected": len(errors),
        "review_pending": len(drafts),
        "accepted_drafts": 0,
        "work_tasks_completed": 0,
        "loopback_requests": len(selected),
        "external_network_requests": 0,
        "code_changes": 0,
        "credentials_used": False,
        "broker_connected": False,
        "orders_sent": 0,
        "automatic_acceptance": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
        "idempotent_replay": False,
    }
    run_id = f"drafts-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-{input_fingerprint[:8]}"
    summary["run_id"] = run_id
    audit = _audit(summary, drafts=drafts, packages=packages, config=config)
    artifact_dir = runtime_root / "artifacts" / "drafts" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "drafts.json", drafts)
    _write_json(artifact_dir / "errors.json", errors)
    _write_json(artifact_dir / "evidence_packages.json", packages)
    _write_json(artifact_dir / "candidate_plan.json", _candidate_plan(candidate_packages))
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
        "accepted_drafts": 0,
        "work_tasks_completed": 0,
        "external_network_requests": 0,
        "broker_connected": False,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "manifest.json", manifest)
    record: dict[str, object] = {
        "schema_version": 1,
        "sequence": len(ledger) + 1,
        "run_id": run_id,
        "run_key": run_key,
        "queue_run_id": queue_dir.name,
        "attempt_number": attempt_number,
        "as_of": as_of.isoformat(),
        "input_fingerprint": input_fingerprint,
        "artifact_dir": artifact_dir.relative_to(runtime_root).as_posix(),
        "previous_record_hash": str(ledger[-1]["record_hash"]) if ledger else None,
        "policy": DRAFT_POLICY,
        "drafts_created": len(drafts),
        "accepted_drafts": 0,
        "work_tasks_completed": 0,
        "external_network_requests": 0,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    record["record_hash"] = _record_hash(record)
    _commit_ledger(ledger_path, ledger, record)
    return ResearchDraftOutcome(run_id, artifact_dir, summary, False)


def preflight_research_drafts(
    runtime_root: Path,
    *,
    as_of: date,
    config_path: Path,
    work_run_id: str | None = None,
    now: datetime | None = None,
) -> ResearchDraftOutcome:
    """Measure sealed evidence relevance without contacting a language model."""
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise ResearchDraftError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    config = load_research_draft_config(config_path)
    queue_dir = _queue_directory(runtime_root, as_of=as_of, run_id=work_run_id)
    queue_summary = _required_json(queue_dir / "summary.json")
    queue_tasks = _required_json_list(queue_dir / "tasks.json")
    if queue_summary.get("policy") != QUEUE_POLICY:
        raise ResearchDraftError("work queue does not satisfy the proposal-only policy")
    if _iso_date(queue_summary.get("as_of"), "work queue as_of") > as_of:
        raise ResearchDraftError("future work queue cannot enter a historical draft preflight")
    selected, _, packages = _prepare_evidence_plan(
        runtime_root,
        queue_tasks=queue_tasks,
        as_of=as_of,
        config=config,
    )
    ready = sum(package["relevance"]["status"] == "adequate" for package in packages)
    blocked = len(packages) - ready
    coverages = [
        float(package["relevance"]["question_term_coverage"]) for package in packages
    ]
    scores = [int(package["relevance"]["best_score"]) for package in packages]
    input_fingerprint = _hash_json(
        {
            "schema_version": 1,
            "as_of": as_of.isoformat(),
            "queue_run_id": queue_dir.name,
            "queue_task_fingerprint": queue_summary.get("task_fingerprint"),
            "config": config.to_dict(),
            "packages": packages,
        }
    )
    run_id = f"preflight-{as_of.strftime('%Y%m%d')}-{input_fingerprint[:8]}"
    artifact_dir = runtime_root / "artifacts" / "draft-preflight" / run_id
    if artifact_dir.is_dir():
        summary = _required_json(artifact_dir / "summary.json")
        if summary.get("input_fingerprint") != input_fingerprint:
            raise ResearchDraftError("preflight artifact fingerprint collision")
        return ResearchDraftOutcome(
            run_id,
            artifact_dir,
            {**summary, "idempotent_replay": True},
            True,
        )
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": "ready" if blocked == 0 else "blocked",
        "policy": PREFLIGHT_POLICY,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        "queue_run_id": queue_dir.name,
        "input_fingerprint": input_fingerprint,
        "tasks_inspected": len(packages),
        "tasks_ready": ready,
        "tasks_blocked": blocked,
        "tasks_planned": len(selected),
        "tasks_deferred": ready - len(selected),
        "planner_policy": "priority_relevance_ticker_question_diversity_v1",
        "average_question_term_coverage": (
            round(sum(coverages) / len(coverages), 6) if coverages else 0.0
        ),
        "minimum_question_term_coverage_observed": min(coverages, default=0.0),
        "best_relevance_score_observed": max(scores, default=0),
        "model_requests": 0,
        "loopback_requests": 0,
        "external_network_requests": 0,
        "code_changes": 0,
        "credentials_used": False,
        "broker_connected": False,
        "orders_sent": 0,
        "automatic_execution": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
        "idempotent_replay": False,
    }
    audit = _preflight_audit(summary, packages=packages)
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "evidence_packages.json", packages)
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
        "model_requests": 0,
        "external_network_requests": 0,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "manifest.json", manifest)
    return ResearchDraftOutcome(run_id, artifact_dir, summary, False)


def _evidence_package(
    runtime_root: Path,
    *,
    task: dict[str, object],
    as_of: date,
    maximum_fragments: int,
    minimum_relevance_score: int,
    minimum_question_term_coverage: float,
    fail_on_insufficient_relevance: bool = True,
) -> dict[str, object]:
    source_artifact = task.get("source_artifact")
    if not isinstance(source_artifact, str):
        raise ResearchDraftError("delegable task is missing its source artifact")
    source_path = _contained_file(runtime_root, source_artifact)
    expected_hash = task.get("source_sha256")
    if not isinstance(expected_hash, str) or _file_sha256(source_path) != expected_hash:
        raise ResearchDraftError("delegable task source hash does not match the sealed queue")
    if source_path.name != "summary.json":
        raise ResearchDraftError("delegable task must originate from a research summary")
    relative_source = source_path.relative_to(runtime_root)
    ticker = task.get("ticker")
    if (
        not isinstance(ticker, str)
        or len(relative_source.parts) < 5
        or relative_source.parts[:2] != ("artifacts", "research")
        or relative_source.parts[2] != ticker
    ):
        raise ResearchDraftError("delegable task is not bound to its ticker research artifact")
    source_summary = _required_json(source_path)
    if str(source_summary.get("ticker")) != ticker:
        raise ResearchDraftError("delegable task ticker differs from its research summary")
    if _iso_date(source_summary.get("as_of"), "research summary as_of") > as_of:
        raise ResearchDraftError("future research summary entered the draft batch")
    questions = source_summary.get("open_questions")
    if not isinstance(questions, list) or task.get("title") not in questions:
        raise ResearchDraftError("delegable task is not present in sealed open questions")
    evidence_path = source_path.parent / "evidence.csv"
    if not evidence_path.is_file():
        raise ResearchDraftError("sealed research source has no evidence.csv")
    evidence_hash = _file_sha256(evidence_path)
    expected_evidence_hash = task.get("evidence_sha256")
    if expected_evidence_hash is not None and expected_evidence_hash != evidence_hash:
        raise ResearchDraftError("evidence hash does not match the sealed work queue")
    fragments = _load_evidence(evidence_path, as_of=as_of, ticker=ticker)
    selected, relevance = select_relevant_evidence(
        str(task.get("title", "")),
        fragments,
        maximum_fragments,
        minimum_score=minimum_relevance_score,
        minimum_question_term_coverage=minimum_question_term_coverage,
    )
    if fail_on_insufficient_relevance and relevance.status != "adequate":
        raise ResearchDraftError(
            "sealed research source failed the deterministic evidence relevance gate"
        )
    return {
        "task_id": task["task_id"],
        "ticker": task["ticker"],
        "research_question": task["title"],
        "source_artifact": source_path.relative_to(runtime_root).as_posix(),
        "source_summary_sha256": expected_hash,
        "evidence_artifact": evidence_path.relative_to(runtime_root).as_posix(),
        "evidence_sha256": evidence_hash,
        "evidence_binding_status": (
            "queue_sealed" if expected_evidence_hash is not None else "batch_sealed_legacy_queue"
        ),
        "relevance": relevance.to_dict(),
        "fragment_ids": [fragment.fragment_id for fragment in selected],
        "fragments": [asdict(fragment) for fragment in selected],
    }


def _load_evidence(
    path: Path, *, as_of: date, ticker: str
) -> tuple[EvidenceFragment, ...]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error) as exc:
        raise ResearchDraftError(f"cannot read sealed evidence {path.name}: {exc}") from exc
    fragments: list[EvidenceFragment] = []
    for row in rows:
        try:
            fragment = EvidenceFragment(
                fragment_id=row["fragment_id"],
                document_id=row["document_id"],
                ticker=row["ticker"],
                cik=int(row["cik"]),
                accession_number=row["accession_number"],
                form=row["form"],
                filing_date=row["filing_date"],
                report_date=row["report_date"],
                document_url=row["document_url"],
                source_hash=row["source_hash"],
                observed_at=row["observed_at"],
                section=row["section"],
                chunk_index=int(row["chunk_index"]),
                char_start=int(row["char_start"]),
                char_end=int(row["char_end"]),
                text=row["text"],
                evidence_label=row["evidence_label"],
                confidence=row["confidence"],
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ResearchDraftError("sealed evidence contains an invalid fragment") from exc
        if _iso_date(fragment.filing_date, "filing_date") > as_of:
            raise ResearchDraftError("future filing entered the draft evidence package")
        if _iso_datetime_date(fragment.observed_at, "observed_at") > as_of:
            raise ResearchDraftError("future observation entered the draft evidence package")
        if fragment.ticker != ticker:
            raise ResearchDraftError("cross-ticker fragment entered the draft evidence package")
        fragments.append(fragment)
    return tuple(fragments)


def _queue_directory(runtime_root: Path, *, as_of: date, run_id: str | None) -> Path:
    root = (runtime_root / "artifacts" / "work").resolve()
    if run_id is not None:
        if not QUEUE_RUN_PATTERN.fullmatch(run_id):
            raise ResearchDraftError("invalid work queue run identifier")
        directory = (root / run_id).resolve()
        if directory.parent != root or not directory.is_dir():
            raise ResearchDraftError("requested work queue does not exist")
        return directory
    if not root.is_dir():
        raise ResearchDraftError("no work queue is available")
    for directory in sorted((path for path in root.iterdir() if path.is_dir()), reverse=True):
        summary_path = directory / "summary.json"
        if not summary_path.is_file():
            continue
        summary = _required_json(summary_path)
        if _iso_date(summary.get("as_of"), "work queue as_of") <= as_of:
            return directory
    raise ResearchDraftError("no work queue is visible at the requested cutoff")


def _contained_file(runtime_root: Path, relative_path: str) -> Path:
    candidate = (runtime_root / relative_path).resolve()
    try:
        candidate.relative_to(runtime_root)
    except ValueError as exc:
        raise ResearchDraftError("task source escapes the runtime root") from exc
    if not candidate.is_file():
        raise ResearchDraftError("task source artifact does not exist")
    return candidate


def _fragment_from_dict(payload: object) -> EvidenceFragment:
    if not isinstance(payload, dict):
        raise ResearchDraftError("evidence package contains an invalid fragment")
    try:
        return EvidenceFragment(**payload)
    except TypeError as exc:
        raise ResearchDraftError("evidence package fragment schema is invalid") from exc


def _candidate_plan(packages: list[dict[str, object]]) -> list[dict[str, object]]:
    return [
        {
            "task_id": package["task_id"],
            "ticker": package["ticker"],
            "research_question": package["research_question"],
            "source_summary_sha256": package["source_summary_sha256"],
            "evidence_sha256": package["evidence_sha256"],
            "fragment_ids": package["fragment_ids"],
            "relevance": package["relevance"],
            "planning": package["planning"],
        }
        for package in packages
    ]


def _audit(
    summary: dict[str, object],
    *,
    drafts: list[dict[str, object]],
    packages: list[dict[str, object]],
    config: ResearchDraftConfig,
) -> dict[str, object]:
    allowed_citations = {
        str(package["task_id"]): set(package["fragment_ids"]) for package in packages
    }
    citations_valid = all(
        all(
            set(observation["fragment_ids"]) <= allowed_citations[str(draft["task_id"])]
            for observation in draft["observations"]
        )
        for draft in drafts
    )
    checks = [
        _check("human_review_only_policy", summary["policy"] == DRAFT_POLICY),
        _check(
            "batch_limit_respected",
            int(summary["tasks_selected"]) <= config.maximum_drafts_per_run,
        ),
        _check(
            "planned_batch_matches_requests",
            summary["tasks_selected"] == summary["model_requests"],
        ),
        _check("citations_bound_to_inputs", citations_valid),
        _check(
            "evidence_relevance_gate_passed",
            all(package["relevance"]["status"] == "adequate" for package in packages),
        ),
        _check("all_drafts_unreviewed", all(draft["accepted"] is False for draft in drafts)),
        _check("automatic_acceptance_absent", summary["automatic_acceptance"] is None),
        _check("work_tasks_not_completed", summary["work_tasks_completed"] == 0),
        _check("external_network_unused", summary["external_network_requests"] == 0),
        _check("code_unchanged", summary["code_changes"] == 0),
        _check("credentials_unused", summary["credentials_used"] is False),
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


def _preflight_audit(
    summary: dict[str, object], *, packages: list[dict[str, object]]
) -> dict[str, object]:
    inspected = int(summary["tasks_inspected"])
    ready = int(summary["tasks_ready"])
    blocked = int(summary["tasks_blocked"])
    planned = int(summary["tasks_planned"])
    deferred = int(summary["tasks_deferred"])
    checks = [
        _check("preflight_only_policy", summary["policy"] == PREFLIGHT_POLICY),
        _check("all_selected_tasks_inspected", inspected == len(packages)),
        _check("readiness_partition_complete", ready + blocked == inspected),
        _check("planned_batch_is_ready", planned <= ready),
        _check("ready_partition_complete", planned + deferred == ready),
        _check(
            "planner_annotations_complete",
            all(isinstance(package.get("planning"), dict) for package in packages),
        ),
        _check("model_unused", summary["model_requests"] == 0),
        _check("loopback_unused", summary["loopback_requests"] == 0),
        _check("external_network_unused", summary["external_network_requests"] == 0),
        _check("code_unchanged", summary["code_changes"] == 0),
        _check("credentials_unused", summary["credentials_used"] is False),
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
        "gate_result": "ready" if blocked == 0 else "blocked",
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def _validate_config(config: ResearchDraftConfig) -> None:
    if config.schema_version != 1 or config.policy != DRAFT_POLICY:
        raise ResearchDraftError("unsupported research-draft schema or policy")
    if not config.model.strip() or len(config.model) > 100:
        raise ResearchDraftError("research-draft model is invalid")
    parsed = urllib.parse.urlparse(config.endpoint)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ResearchDraftError("research-draft endpoint must be loopback HTTP")
    if not 0 <= config.maximum_drafts_per_run <= 20:
        raise ResearchDraftError("maximum_drafts_per_run must be between 0 and 20")
    if not 1 <= config.maximum_fragments_per_draft <= 8:
        raise ResearchDraftError("maximum_fragments_per_draft must be between 1 and 8")
    if not 200 <= config.fragment_character_limit <= 2_000:
        raise ResearchDraftError("fragment_character_limit must be between 200 and 2000")
    if not 1 <= config.request_timeout_seconds <= 600:
        raise ResearchDraftError("request_timeout_seconds must be between 1 and 600")
    if not 1 <= config.minimum_relevance_score <= 100:
        raise ResearchDraftError("minimum_relevance_score must be between 1 and 100")
    if not 0 < config.minimum_question_term_coverage <= 1:
        raise ResearchDraftError("minimum_question_term_coverage must be in (0, 1]")


def _load_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    records: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise ResearchDraftError(f"blank line in draft ledger at {line_number}")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ResearchDraftError(f"invalid draft ledger JSON at {line_number}") from exc
        if not isinstance(record, dict) or record.get("sequence") != line_number:
            raise ResearchDraftError("draft ledger sequence is not contiguous")
        if record.get("previous_record_hash") != previous_hash:
            raise ResearchDraftError("draft ledger chain link is invalid")
        if record.get("record_hash") != _record_hash(record):
            raise ResearchDraftError("draft ledger record hash is invalid")
        if (
            record.get("policy") != DRAFT_POLICY
            or record.get("accepted_drafts") != 0
            or record.get("work_tasks_completed") != 0
            or record.get("external_network_requests") != 0
            or record.get("orders_sent") != 0
            or record.get("live_trading") is not False
        ):
            raise ResearchDraftError("draft ledger violates human-review invariants")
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
        raise ResearchDraftError("draft ledger changed concurrently; append aborted")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".jsonl.tmp")
    temporary.write_text(
        "".join(
            json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
            for item in [*current, record]
        ),
        encoding="utf-8",
    )
    temporary.replace(path)
    verified = _load_ledger(path)
    if not verified or verified[-1]["record_hash"] != record["record_hash"]:
        raise ResearchDraftError("draft ledger verification failed after append")


def _iso_date(value: object, label: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ResearchDraftError(f"{label} is invalid") from exc


def _iso_datetime_date(value: object, label: str) -> date:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError as exc:
        raise ResearchDraftError(f"{label} is invalid") from exc


def _record_hash(record: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in record.items() if key != "record_hash"})


def _hash_json(value: object) -> str:
    raw = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _required_json(path: Path) -> dict[str, object]:
    value = _json_value(path)
    if not isinstance(value, dict):
        raise ResearchDraftError(f"draft source {path.name} must contain an object")
    return value


def _required_json_list(path: Path) -> list[dict[str, object]]:
    value = _json_value(path)
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ResearchDraftError(f"draft source {path.name} must contain an object array")
    return value


def _json_value(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResearchDraftError(f"cannot read draft source {path.name}: {exc}") from exc


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def _check(check_id: str, passed: bool) -> dict[str, object]:
    return {"id": check_id, "passed": bool(passed), "blocking": True}
