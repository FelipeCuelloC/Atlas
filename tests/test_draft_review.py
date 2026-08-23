from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas_finance.draft_review import (
    DraftReviewError,
    aggregate_draft_review_metrics,
    record_draft_review,
)

DRAFT_RUN_ID = "drafts-20260823T002942472261Z-083b113e"


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _runtime(root: Path) -> Path:
    directory = root / "artifacts" / "drafts" / DRAFT_RUN_ID
    _write_json(
        directory / "summary.json",
        {
            "run_id": DRAFT_RUN_ID,
            "status": "complete",
            "policy": "local_cited_drafts_human_review_only",
        },
    )
    _write_json(
        directory / "drafts.json",
        [
            {
                "task_id": "task-aapl",
                "ticker": "AAPL",
                "research_question": "What changed?",
                "generated_at": "2026-08-23T00:30:00+00:00",
                "status": "draft_unreviewed",
                "review_status": "pending_human_review",
                "human_review_required": True,
                "accepted": False,
                "work_task_completed": False,
                "recommendation": None,
                "input_fragment_ids": ["fragment-1"],
                "observations": [
                    {"text": "A cited statement.", "fragment_ids": ["fragment-1"]}
                ],
            }
        ],
    )
    _write_json(directory / "audit.json", {"blocking_checks_passed": True})
    _write_json(
        directory / "manifest.json",
        {
            "artifact_sha256": {
                name: _hash(directory / name)
                for name in ("summary.json", "drafts.json", "audit.json")
            }
        },
    )
    return root


def _review(root: Path, **overrides: object):
    values: dict[str, object] = {
        "draft_run_id": DRAFT_RUN_ID,
        "task_id": "task-aapl",
        "verdict": "useful",
        "citation_check": "pass",
        "relevance_check": "pass",
        "factual_check": "pass",
        "minutes_saved": 12,
        "reviewer_label": "felipe",
        "note": "Useful starting point.",
        "human_confirmed": True,
        "now": datetime(2026, 8, 23, 1, tzinfo=UTC),
    }
    values.update(overrides)
    return record_draft_review(root, **values)  # type: ignore[arg-type]


def test_human_review_is_measured_without_accepting_source_or_completing_task(
    tmp_path: Path,
) -> None:
    root = _runtime(tmp_path)
    source = root / "artifacts" / "drafts" / DRAFT_RUN_ID / "drafts.json"
    before = _hash(source)

    outcome = _review(root)

    assert _hash(source) == before
    assert outcome.summary["reviews_total"] == 1
    assert outcome.summary["useful_reviews"] == 1
    assert outcome.summary["total_minutes_saved"] == 12
    assert outcome.summary["source_drafts_accepted"] == 0
    assert outcome.summary["work_tasks_completed"] == 0
    review = json.loads((outcome.artifact_dir / "review.json").read_text("utf-8"))
    metrics = json.loads((outcome.artifact_dir / "metrics.json").read_text("utf-8"))
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text("utf-8"))
    assert review["human_confirmed"] is True
    assert review["source_draft_accepted"] is False
    assert metrics["useful_rate"] == 1.0
    assert metrics["sample_status"] == "insufficient_sample"
    assert metrics["quality_claim"] is None
    assert audit["blocking_checks_passed"] is True


def test_exact_review_is_idempotent_but_revision_is_rejected(tmp_path: Path) -> None:
    root = _runtime(tmp_path)
    first = _review(root)
    second = _review(root, now=datetime(2026, 8, 23, 2, tzinfo=UTC))

    assert second.review_id == first.review_id
    assert second.idempotent_replay is True
    assert len((root / "state" / "draft_reviews.jsonl").read_text().splitlines()) == 1

    with pytest.raises(DraftReviewError, match="immutable human review"):
        _review(
            root,
            verdict="needs_revision",
            factual_check="fail",
            minutes_saved=0,
        )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"human_confirmed": False}, "human confirmation"),
        ({"verdict": "useful", "factual_check": "not_checked"}, "all three checks"),
        (
            {"verdict": "rejected", "citation_check": "pass", "relevance_check": "pass"},
            "failed check",
        ),
        ({"minutes_saved": -1}, "between 0 and 480"),
        ({"minutes_saved": 1.5}, "must be an integer"),
        (
            {"verdict": "needs_revision", "note": "short"},
            "explanatory note",
        ),
    ],
)
def test_review_input_fails_closed(
    tmp_path: Path, overrides: dict[str, object], message: str
) -> None:
    root = _runtime(tmp_path)
    with pytest.raises(DraftReviewError, match=message):
        _review(root, **overrides)


def test_tampered_source_and_future_review_fail_closed(tmp_path: Path) -> None:
    root = _runtime(tmp_path / "tampered")
    drafts = root / "artifacts" / "drafts" / DRAFT_RUN_ID / "drafts.json"
    drafts.write_text(drafts.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(DraftReviewError, match="hash mismatch"):
        _review(root)

    future = _runtime(tmp_path / "future")
    with pytest.raises(DraftReviewError, match="cannot predate"):
        _review(future, now=datetime(2026, 8, 22, 23, tzinfo=UTC))


def test_tampered_review_ledger_fails_closed(tmp_path: Path) -> None:
    root = _runtime(tmp_path)
    _review(root)
    ledger = root / "state" / "draft_reviews.jsonl"
    record = json.loads(ledger.read_text(encoding="utf-8"))
    record["minutes_saved"] = 999
    ledger.write_text(json.dumps(record) + "\n", encoding="utf-8")

    with pytest.raises(DraftReviewError, match="record hash"):
        _review(root)


def test_quality_metrics_remain_descriptive_after_declared_sample_threshold() -> None:
    reviews = [
        {
            "verdict": "useful" if index < 6 else "needs_revision",
            "citation_check": "pass",
            "relevance_check": "pass" if index < 7 else "fail",
            "factual_check": "pass" if index < 6 else "not_checked",
            "minutes_saved": index,
        }
        for index in range(10)
    ]

    metrics = aggregate_draft_review_metrics(reviews)

    assert metrics["sample_status"] == "descriptive_sample_available"
    assert metrics["useful_rate"] == 0.6
    assert metrics["relevance_pass_rate"] == 0.7
    assert metrics["total_minutes_saved"] == 45
    assert metrics["quality_claim"] is None
