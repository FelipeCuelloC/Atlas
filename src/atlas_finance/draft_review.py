from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

REVIEW_POLICY = "explicit_human_draft_quality_measurement_only"
MINIMUM_REVIEWS_FOR_QUALITY_RATE = 10
DRAFT_RUN_PATTERN = re.compile(r"drafts-[0-9TZ-]{20,40}-[a-f0-9]{8}")
REVIEWER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,63}")
VERDICTS = {"useful", "needs_revision", "rejected"}
CHECK_RESULTS = {"pass", "fail", "not_checked"}


class DraftReviewError(RuntimeError):
    """Raised when human draft feedback cannot be recorded without weakening lineage."""


@dataclass(frozen=True)
class DraftReviewOutcome:
    review_id: str
    artifact_dir: Path
    summary: dict[str, object]
    idempotent_replay: bool


def record_draft_review(
    runtime_root: Path,
    *,
    draft_run_id: str,
    task_id: str,
    verdict: str,
    citation_check: str,
    relevance_check: str,
    factual_check: str,
    minutes_saved: int,
    reviewer_label: str,
    note: str = "",
    human_confirmed: bool,
    now: datetime | None = None,
) -> DraftReviewOutcome:
    runtime_root = runtime_root.resolve()
    reviewed_at = now or datetime.now(UTC)
    if reviewed_at.tzinfo is None:
        raise DraftReviewError("now must be timezone-aware")
    reviewed_at = reviewed_at.astimezone(UTC)
    normalized = _validated_input(
        task_id=task_id,
        verdict=verdict,
        citation_check=citation_check,
        relevance_check=relevance_check,
        factual_check=factual_check,
        minutes_saved=minutes_saved,
        reviewer_label=reviewer_label,
        note=note,
        human_confirmed=human_confirmed,
    )
    draft_dir = _draft_directory(runtime_root, draft_run_id)
    source_hashes = _verify_draft_artifact(draft_dir)
    draft_summary = _required_json(draft_dir / "summary.json")
    drafts = _required_json_list(draft_dir / "drafts.json")
    matches = [draft for draft in drafts if draft.get("task_id") == normalized["task_id"]]
    if len(matches) != 1:
        raise DraftReviewError("task_id must identify exactly one stored draft")
    draft = matches[0]
    _validate_source_draft(draft, summary=draft_summary, reviewed_at=reviewed_at)

    review_input: dict[str, object] = {
        "schema_version": 1,
        "policy": REVIEW_POLICY,
        "draft_run_id": draft_run_id,
        "task_id": normalized["task_id"],
        "ticker": draft.get("ticker"),
        "research_question": draft.get("research_question"),
        "reviewer_label": normalized["reviewer_label"],
        "verdict": normalized["verdict"],
        "citation_check": normalized["citation_check"],
        "relevance_check": normalized["relevance_check"],
        "factual_check": normalized["factual_check"],
        "minutes_saved": normalized["minutes_saved"],
        "note": normalized["note"],
        "human_confirmed": True,
        "source_sha256": source_hashes,
    }
    review_key = _hash_json(review_input)
    ledger_path = runtime_root / "state" / "draft_reviews.jsonl"
    ledger = _load_ledger(ledger_path)
    existing = next((row for row in ledger if row.get("review_key") == review_key), None)
    if existing is not None:
        artifact_dir = runtime_root / str(existing["artifact_dir"])
        summary = _required_json(artifact_dir / "summary.json")
        return DraftReviewOutcome(
            review_id=str(existing["review_id"]),
            artifact_dir=artifact_dir,
            summary={**summary, "idempotent_replay": True},
            idempotent_replay=True,
        )
    if any(
        row.get("draft_run_id") == draft_run_id
        and row.get("task_id") == normalized["task_id"]
        for row in ledger
    ):
        raise DraftReviewError("this stored draft already has an immutable human review")

    review_id = (
        f"review-{reviewed_at.strftime('%Y%m%dT%H%M%S%fZ')}-{review_key[:8]}"
    )
    review = {
        **review_input,
        "review_id": review_id,
        "reviewed_at": reviewed_at.isoformat(),
        "draft_status_unchanged": True,
        "source_draft_accepted": False,
        "work_task_completed": False,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    all_reviews = [_review_projection(row) for row in ledger] + [review]
    metrics = aggregate_draft_review_metrics(all_reviews)
    summary: dict[str, object] = {
        "schema_version": 1,
        "review_id": review_id,
        "status": "complete",
        "policy": REVIEW_POLICY,
        "reviewed_at": reviewed_at.isoformat(),
        "draft_run_id": draft_run_id,
        "task_id": normalized["task_id"],
        "ticker": draft.get("ticker"),
        "verdict": normalized["verdict"],
        "reviews_total": metrics["reviews_total"],
        "useful_reviews": metrics["useful_reviews"],
        "needs_revision_reviews": metrics["needs_revision_reviews"],
        "rejected_reviews": metrics["rejected_reviews"],
        "total_minutes_saved": metrics["total_minutes_saved"],
        "idempotent_replay": False,
        "human_confirmed": True,
        "model_requests": 0,
        "external_network_requests": 0,
        "code_changes": 0,
        "credentials_used": False,
        "broker_connected": False,
        "orders_sent": 0,
        "source_drafts_accepted": 0,
        "work_tasks_completed": 0,
        "automatic_conclusion": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    audit = _audit(review, summary=summary, metrics=metrics)
    artifact_dir = runtime_root / "artifacts" / "draft-reviews" / review_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "review.json", review)
    _write_json(artifact_dir / "metrics.json", metrics)
    _write_json(artifact_dir / "audit.json", audit)
    manifest = {
        "schema_version": 1,
        "review_id": review_id,
        "artifact_sha256": {
            path.name: _file_sha256(path)
            for path in sorted(artifact_dir.iterdir())
            if path.is_file()
        },
        "source_drafts_accepted": 0,
        "work_tasks_completed": 0,
        "external_network_requests": 0,
        "broker_connected": False,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "manifest.json", manifest)

    record: dict[str, object] = {
        **review,
        "sequence": len(ledger) + 1,
        "review_key": review_key,
        "artifact_dir": artifact_dir.relative_to(runtime_root).as_posix(),
        "previous_record_hash": str(ledger[-1]["record_hash"]) if ledger else None,
    }
    record["record_hash"] = _record_hash(record)
    _commit_ledger(ledger_path, ledger, record)
    return DraftReviewOutcome(review_id, artifact_dir, summary, False)


def aggregate_draft_review_metrics(
    reviews: list[dict[str, object]],
) -> dict[str, object]:
    total = len(reviews)
    counts = {
        verdict: sum(review.get("verdict") == verdict for review in reviews)
        for verdict in sorted(VERDICTS)
    }

    def checked_rate(key: str) -> tuple[int, float | None]:
        checked = [review for review in reviews if review.get(key) in {"pass", "fail"}]
        passed = sum(review.get(key) == "pass" for review in checked)
        return len(checked), passed / len(checked) if checked else None

    citation_checked, citation_pass_rate = checked_rate("citation_check")
    relevance_checked, relevance_pass_rate = checked_rate("relevance_check")
    factual_checked, factual_pass_rate = checked_rate("factual_check")
    total_minutes = sum(int(review.get("minutes_saved", 0)) for review in reviews)
    enough = total >= MINIMUM_REVIEWS_FOR_QUALITY_RATE
    return {
        "schema_version": 1,
        "reviews_total": total,
        "useful_reviews": counts["useful"],
        "needs_revision_reviews": counts["needs_revision"],
        "rejected_reviews": counts["rejected"],
        "useful_rate": counts["useful"] / total if total else None,
        "citation_checks": citation_checked,
        "citation_pass_rate": citation_pass_rate,
        "relevance_checks": relevance_checked,
        "relevance_pass_rate": relevance_pass_rate,
        "factual_checks": factual_checked,
        "factual_pass_rate": factual_pass_rate,
        "total_minutes_saved": total_minutes,
        "mean_minutes_saved": total_minutes / total if total else None,
        "minimum_reviews_for_quality_rate": MINIMUM_REVIEWS_FOR_QUALITY_RATE,
        "sample_status": "descriptive_sample_available" if enough else "insufficient_sample",
        "quality_claim": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def empty_draft_review_metrics() -> dict[str, object]:
    return aggregate_draft_review_metrics([])


def _validated_input(**values: object) -> dict[str, object]:
    task_id = str(values["task_id"]).strip()
    reviewer = str(values["reviewer_label"]).strip()
    verdict = str(values["verdict"])
    checks = {
        key: str(values[key])
        for key in ("citation_check", "relevance_check", "factual_check")
    }
    raw_minutes = values["minutes_saved"]
    if isinstance(raw_minutes, bool) or (
        isinstance(raw_minutes, float) and not raw_minutes.is_integer()
    ):
        raise DraftReviewError("minutes_saved must be an integer")
    try:
        minutes_saved = int(raw_minutes)
    except (TypeError, ValueError) as exc:
        raise DraftReviewError("minutes_saved must be an integer") from exc
    note = " ".join(str(values["note"]).split())
    if values["human_confirmed"] is not True:
        raise DraftReviewError("explicit human confirmation is required")
    if not task_id or len(task_id) > 200:
        raise DraftReviewError("task_id is invalid")
    if not REVIEWER_PATTERN.fullmatch(reviewer):
        raise DraftReviewError("reviewer_label must be a short local identifier")
    if verdict not in VERDICTS:
        raise DraftReviewError("unsupported draft-review verdict")
    if any(value not in CHECK_RESULTS for value in checks.values()):
        raise DraftReviewError("draft-review checks must be pass, fail or not_checked")
    if verdict == "useful" and any(value != "pass" for value in checks.values()):
        raise DraftReviewError("a useful verdict requires all three checks to pass")
    if verdict == "rejected" and "fail" not in checks.values():
        raise DraftReviewError("a rejected verdict requires at least one failed check")
    if not 0 <= minutes_saved <= 480:
        raise DraftReviewError("minutes_saved must be between 0 and 480")
    if len(note) > 1_000:
        raise DraftReviewError("review note must contain at most 1000 characters")
    if verdict != "useful" and len(note) < 10:
        raise DraftReviewError("a revision or rejection requires an explanatory note")
    return {
        "task_id": task_id,
        "reviewer_label": reviewer,
        "verdict": verdict,
        **checks,
        "minutes_saved": minutes_saved,
        "note": note,
    }


def _draft_directory(runtime_root: Path, run_id: str) -> Path:
    if not DRAFT_RUN_PATTERN.fullmatch(run_id):
        raise DraftReviewError("invalid draft run identifier")
    root = (runtime_root / "artifacts" / "drafts").resolve()
    directory = (root / run_id).resolve()
    if directory.parent != root or not directory.is_dir():
        raise DraftReviewError("requested draft run does not exist")
    return directory


def _verify_draft_artifact(directory: Path) -> dict[str, str]:
    manifest = _required_json(directory / "manifest.json")
    raw_hashes = manifest.get("artifact_sha256")
    if not isinstance(raw_hashes, dict):
        raise DraftReviewError("draft manifest has no artifact hashes")
    required = ("summary.json", "drafts.json", "audit.json")
    hashes: dict[str, str] = {}
    for name in required:
        expected = raw_hashes.get(name)
        path = directory / name
        if not isinstance(expected, str) or not path.is_file():
            raise DraftReviewError(f"draft manifest does not seal {name}")
        actual = _file_sha256(path)
        if actual != expected:
            raise DraftReviewError(f"draft artifact hash mismatch for {name}")
        hashes[name] = actual
    audit = _required_json(directory / "audit.json")
    if audit.get("blocking_checks_passed") is not True:
        raise DraftReviewError("draft batch did not pass its blocking audit")
    return hashes


def _validate_source_draft(
    draft: dict[str, object], *, summary: dict[str, object], reviewed_at: datetime
) -> None:
    generated = _iso_datetime(draft.get("generated_at"), "draft generated_at")
    if generated > reviewed_at:
        raise DraftReviewError("a human review cannot predate its source draft")
    if (
        summary.get("policy") != "local_cited_drafts_human_review_only"
        or draft.get("status") != "draft_unreviewed"
        or draft.get("review_status") != "pending_human_review"
        or draft.get("human_review_required") is not True
        or draft.get("accepted") is not False
        or draft.get("work_task_completed") is not False
        or draft.get("recommendation") is not None
    ):
        raise DraftReviewError("source draft violates the human-review-only contract")
    allowed = draft.get("input_fragment_ids")
    observations = draft.get("observations")
    if not isinstance(allowed, list) or not isinstance(observations, list):
        raise DraftReviewError("source draft has no valid citation envelope")
    allowed_ids = {str(value) for value in allowed}
    for observation in observations:
        citations = observation.get("fragment_ids") if isinstance(observation, dict) else None
        if (
            not isinstance(citations, list)
            or not citations
            or any(str(value) not in allowed_ids for value in citations)
        ):
            raise DraftReviewError("source draft contains an invalid citation")


def _audit(
    review: dict[str, object],
    *,
    summary: dict[str, object],
    metrics: dict[str, object],
) -> dict[str, object]:
    checks = [
        _check("explicit_human_confirmation", review["human_confirmed"] is True),
        _check("source_draft_unchanged", review["draft_status_unchanged"] is True),
        _check("source_draft_not_accepted", summary["source_drafts_accepted"] == 0),
        _check("work_task_not_completed", summary["work_tasks_completed"] == 0),
        _check("model_not_invoked", summary["model_requests"] == 0),
        _check("external_network_unused", summary["external_network_requests"] == 0),
        _check("code_unchanged", summary["code_changes"] == 0),
        _check("credentials_unused", summary["credentials_used"] is False),
        _check("broker_disconnected", summary["broker_connected"] is False),
        _check("orders_absent", summary["orders_sent"] == 0),
        _check("quality_claim_absent", metrics["quality_claim"] is None),
        _check("recommendation_absent", summary["recommendation"] is None),
        _check("investment_not_enabled", summary["investment_ready"] is False),
        _check("live_trading_disabled", summary["live_trading"] is False),
    ]
    return {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": all(check["passed"] for check in checks),
        "checks": checks,
        "quality_claim": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def _review_projection(record: dict[str, object]) -> dict[str, object]:
    return {
        key: record.get(key)
        for key in (
            "verdict",
            "citation_check",
            "relevance_check",
            "factual_check",
            "minutes_saved",
        )
    }


def _load_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    records: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise DraftReviewError(f"blank line in draft-review ledger at {line_number}")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DraftReviewError(f"invalid draft-review ledger JSON at {line_number}") from exc
        if not isinstance(record, dict) or record.get("sequence") != line_number:
            raise DraftReviewError("draft-review ledger sequence is not contiguous")
        if record.get("previous_record_hash") != previous_hash:
            raise DraftReviewError("draft-review ledger chain link is invalid")
        if record.get("record_hash") != _record_hash(record):
            raise DraftReviewError("draft-review ledger record hash is invalid")
        if (
            record.get("policy") != REVIEW_POLICY
            or record.get("human_confirmed") is not True
            or record.get("source_draft_accepted") is not False
            or record.get("work_task_completed") is not False
            or record.get("recommendation") is not None
            or record.get("investment_ready") is not False
            or record.get("live_trading") is not False
        ):
            raise DraftReviewError("draft-review ledger violates measurement-only invariants")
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
        raise DraftReviewError("draft-review ledger changed concurrently; append aborted")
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
        raise DraftReviewError("draft-review ledger verification failed after append")


def _iso_datetime(value: object, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise DraftReviewError(f"{label} is invalid") from exc
    if parsed.tzinfo is None:
        raise DraftReviewError(f"{label} must be timezone-aware")
    return parsed.astimezone(UTC)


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
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise DraftReviewError(f"cannot read draft artifact {path.name}: {exc}") from exc


def _required_json(path: Path) -> dict[str, object]:
    value = _json_value(path)
    if not isinstance(value, dict):
        raise DraftReviewError(f"draft-review source {path.name} must contain an object")
    return value


def _required_json_list(path: Path) -> list[dict[str, object]]:
    value = _json_value(path)
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise DraftReviewError(f"draft-review source {path.name} must contain an object array")
    return value


def _json_value(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DraftReviewError(f"cannot read draft-review source {path.name}: {exc}") from exc


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def _check(check_id: str, passed: bool) -> dict[str, object]:
    return {"id": check_id, "passed": bool(passed), "blocking": True}
