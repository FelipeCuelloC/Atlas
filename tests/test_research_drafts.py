from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from atlas_finance.documents import EvidenceFragment
from atlas_finance.research_drafts import (
    DRAFT_POLICY,
    ResearchDraftError,
    load_research_draft_config,
    plan_delegable_tasks,
    preflight_research_drafts,
    select_delegable_tasks,
    update_research_drafts,
)

QUEUE_ID = "work-20260822T210000000000Z-aaaaaaaa"


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _config(path: Path, **overrides: object) -> Path:
    payload: dict[str, object] = {
        "schema_version": 1,
        "policy": DRAFT_POLICY,
        "model": "qwen3:4b",
        "endpoint": "http://127.0.0.1:11434",
        "maximum_drafts_per_run": 2,
        "maximum_fragments_per_draft": 2,
        "fragment_character_limit": 400,
        "request_timeout_seconds": 30,
        "minimum_relevance_score": 4,
        "minimum_question_term_coverage": 0.25,
    }
    payload.update(overrides)
    _write_json(path, payload)
    return path


def _fragment(
    fragment_id: str,
    *,
    ticker: str = "AAPL",
    filing_date: str = "2026-07-31",
    observed_at: str = "2026-08-21T12:00:00+00:00",
    text: str = "Revenue and equity appear in the supplied filing excerpt.",
) -> EvidenceFragment:
    return EvidenceFragment(
        fragment_id=fragment_id,
        document_id="doc-1",
        ticker=ticker,
        cik=320193,
        accession_number="0000320193-26-000020",
        form="10-Q",
        filing_date=filing_date,
        report_date="2026-06-27",
        document_url="https://www.sec.gov/Archives/aapl.htm",
        source_hash="a" * 64,
        observed_at=observed_at,
        section="Item 1.",
        chunk_index=0,
        char_start=0,
        char_end=len(text),
        text=text,
        evidence_label="fact_source_reported",
        confidence="high",
    )


def _write_evidence(path: Path, fragments: list[EvidenceFragment]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [asdict(fragment) for fragment in fragments]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _runtime(root: Path, *, future_evidence: bool = False) -> tuple[Path, str]:
    research = root / "artifacts" / "research" / "AAPL" / "research-AAPL-fixture"
    question = "Why does equity conflict across comparative filings?"
    summary = research / "summary.json"
    _write_json(
        summary,
        {"as_of": "2026-08-22", "ticker": "AAPL", "open_questions": [question]},
    )
    evidence = research / "evidence.csv"
    _write_evidence(
        evidence,
        [
            _fragment(
                "fragment-equity",
                observed_at=(
                    "2026-08-23T00:00:00+00:00"
                    if future_evidence
                    else "2026-08-21T12:00:00+00:00"
                ),
            ),
            _fragment("fragment-risk", text="Risk factors are described separately."),
        ],
    )
    source_rel = summary.relative_to(root).as_posix()
    evidence_rel = evidence.relative_to(root).as_posix()
    tasks = [
        {
            "task_id": "task-aapl-equity",
            "status": "proposed",
            "priority": "medium",
            "source_kind": "research_question",
            "source_artifact": source_rel,
            "source_sha256": _sha256(summary),
            "evidence_artifact": evidence_rel,
            "evidence_sha256": _sha256(evidence),
            "ticker": "AAPL",
            "title": question,
            "capability": "local_llm_cited_draft",
            "delegable_to_local_model": True,
            "human_review_required": True,
            "automatic_execution": False,
        },
        {
            "task_id": "task-human",
            "status": "proposed",
            "priority": "high",
            "source_kind": "decision_gap",
            "ticker": None,
            "title": "Define a hypothesis",
            "capability": "human_review",
            "delegable_to_local_model": False,
            "human_review_required": True,
            "automatic_execution": False,
        },
    ]
    queue = root / "artifacts" / "work" / QUEUE_ID
    _write_json(
        queue / "summary.json",
        {
            "run_id": QUEUE_ID,
            "policy": "proposal_only_no_autonomous_execution",
            "as_of": "2026-08-22",
            "task_fingerprint": "fixture-tasks",
        },
    )
    _write_json(queue / "tasks.json", tasks)
    return root, question


def _transport(calls: list[dict[str, object]]):
    def send(_url: str, body: bytes, _timeout: float) -> bytes:
        payload = json.loads(body)
        request = json.loads(payload["messages"][1]["content"])
        calls.append(request)
        fragment_id = request["evidence"][0]["fragment_id"]
        response = {
            "message": {
                "content": json.dumps(
                    {
                        "overview": "Unreviewed local draft.",
                        "observations": [
                            {
                                "text": "The excerpt contains equity text.",
                                "fragment_ids": [fragment_id],
                            }
                        ],
                        "questions": ["Does the taxonomy mapping explain the conflict?"],
                    }
                )
            }
        }
        return json.dumps(response).encode()

    return send


def test_selection_is_stable_bounded_and_does_not_mutate_input() -> None:
    tasks = [
        {"task_id": "human", "capability": "human_review"},
        {
            "task_id": "first",
            "capability": "local_llm_cited_draft",
            "delegable_to_local_model": True,
            "human_review_required": True,
            "automatic_execution": False,
        },
        {
            "task_id": "second",
            "capability": "local_llm_cited_draft",
            "delegable_to_local_model": True,
            "human_review_required": True,
            "automatic_execution": False,
        },
    ]
    original = json.loads(json.dumps(tasks))

    assert [task["task_id"] for task in select_delegable_tasks(tasks, 1)] == ["first"]
    assert select_delegable_tasks(tasks, 0) == []
    assert tasks == original
    with pytest.raises(ResearchDraftError, match="selection limit"):
        select_delegable_tasks(tasks, -1)


def test_planner_prefers_priority_then_ticker_diversity() -> None:
    tasks = [
        {"task_id": "aapl-medium", "ticker": "AAPL", "priority": "medium"},
        {"task_id": "aapl-high", "ticker": "AAPL", "priority": "high"},
        {"task_id": "msft-medium", "ticker": "MSFT", "priority": "medium"},
        {"task_id": "nvda-blocked", "ticker": "NVDA", "priority": "high"},
    ]
    packages = [
        {
            "task_id": task["task_id"],
            "relevance": {
                "status": "insufficient_relevance" if index == 3 else "adequate",
                "question_term_coverage": 1.0,
                "best_score": 10 + index,
                "question_terms": ("cash",) if index < 3 else ("risk",),
            },
        }
        for index, task in enumerate(tasks)
    ]

    selected, selected_packages, annotated = plan_delegable_tasks(tasks, packages, 2)

    assert [task["task_id"] for task in selected] == ["aapl-high", "msft-medium"]
    assert [package["task_id"] for package in selected_packages] == [
        "aapl-high",
        "msft-medium",
    ]
    assert annotated[0]["planning"]["status"] == "ready_not_selected"
    assert annotated[1]["planning"]["planned_batch_position"] == 1
    assert annotated[2]["planning"]["planned_batch_position"] == 2
    assert annotated[3]["planning"]["status"] == "blocked_relevance"

    disabled, _, disabled_annotations = plan_delegable_tasks(tasks, packages, 0)
    assert disabled == []
    assert disabled_annotations[1]["planning"]["status"] == "ready_not_selected"


def test_planner_diversifies_question_families_before_repeating_one() -> None:
    tasks = [
        {"task_id": "aapl-cash", "ticker": "AAPL", "priority": "medium"},
        {"task_id": "msft-cash", "ticker": "MSFT", "priority": "medium"},
        {"task_id": "nvda-revenue", "ticker": "NVDA", "priority": "medium"},
    ]
    packages = [
        {
            "task_id": task["task_id"],
            "relevance": {
                "status": "adequate",
                "question_term_coverage": 1.0,
                "best_score": 20 - index,
                "question_terms": ("cash",) if index < 2 else ("revenue",),
            },
        }
        for index, task in enumerate(tasks)
    ]

    selected, _, _ = plan_delegable_tasks(tasks, packages, 3)

    assert [task["task_id"] for task in selected] == [
        "aapl-cash",
        "nvda-revenue",
        "msft-cash",
    ]


def test_cited_batch_is_unreviewed_audited_and_idempotent(tmp_path: Path) -> None:
    root, question = _runtime(tmp_path)
    calls: list[dict[str, object]] = []
    config = _config(tmp_path / "drafts.json")
    first = update_research_drafts(
        root,
        as_of=date(2026, 8, 22),
        config_path=config,
        now=datetime(2026, 8, 22, 22, tzinfo=UTC),
        transport=_transport(calls),
    )
    second = update_research_drafts(
        root,
        as_of=date(2026, 8, 22),
        config_path=config,
        now=datetime(2026, 8, 22, 23, tzinfo=UTC),
        transport=lambda *_: (_ for _ in ()).throw(AssertionError("Ollama called twice")),
    )

    assert len(calls) == 1
    assert calls[0]["research_question"] == question
    assert calls[0]["evidence"][0]["fragment_id"] == "fragment-equity"
    assert first.summary["drafts_created"] == 1
    assert first.summary["review_pending"] == 1
    assert first.summary["accepted_drafts"] == 0
    assert first.summary["work_tasks_completed"] == 0
    assert first.summary["external_network_requests"] == 0
    assert second.run_id == first.run_id
    assert second.idempotent_replay is True
    drafts = json.loads((first.artifact_dir / "drafts.json").read_text(encoding="utf-8"))
    assert drafts[0]["review_status"] == "pending_human_review"
    assert drafts[0]["accepted"] is False
    assert drafts[0]["evidence_binding_status"] == "queue_sealed"
    audit = json.loads((first.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert audit["blocking_checks_passed"] is True
    assert len((root / "state" / "research_drafts.jsonl").read_text().splitlines()) == 1


def test_source_revision_and_future_evidence_fail_closed(tmp_path: Path) -> None:
    root, _ = _runtime(tmp_path / "source")
    summary = next((root / "artifacts" / "research" / "AAPL").glob("*/summary.json"))
    _write_json(summary, {"as_of": "2026-08-22", "ticker": "AAPL", "open_questions": []})
    with pytest.raises(ResearchDraftError, match="source hash"):
        update_research_drafts(
            root,
            as_of=date(2026, 8, 22),
            config_path=_config(tmp_path / "source-config.json"),
            transport=lambda *_: b"",
        )

    future, _ = _runtime(tmp_path / "future", future_evidence=True)
    with pytest.raises(ResearchDraftError, match="future observation"):
        update_research_drafts(
            future,
            as_of=date(2026, 8, 22),
            config_path=_config(tmp_path / "future-config.json"),
            transport=lambda *_: b"",
        )


def test_unknown_citation_is_recorded_without_accepting_or_completing_task(
    tmp_path: Path,
) -> None:
    root, _ = _runtime(tmp_path)

    def invalid(_url: str, _body: bytes, _timeout: float) -> bytes:
        response = {
            "message": {
                "content": json.dumps(
                    {
                        "overview": "Invalid draft.",
                        "observations": [{"text": "Unsupported.", "fragment_ids": ["invented"]}],
                        "questions": [],
                    }
                )
            }
        }
        return json.dumps(response).encode()

    outcome = update_research_drafts(
        root,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "drafts.json"),
        transport=invalid,
    )

    assert outcome.summary["status"] == "partial"
    assert outcome.summary["drafts_created"] == 0
    assert outcome.summary["drafts_rejected"] == 1
    assert outcome.summary["accepted_drafts"] == 0
    assert outcome.summary["work_tasks_completed"] == 0
    errors = json.loads((outcome.artifact_dir / "errors.json").read_text(encoding="utf-8"))
    assert errors[0]["retry_automatically"] is False


def test_one_changed_config_retry_is_allowed_then_queue_is_sealed(tmp_path: Path) -> None:
    root, _ = _runtime(tmp_path)

    def invalid(_url: str, _body: bytes, _timeout: float) -> bytes:
        return json.dumps(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "overview": "Unsupported draft.",
                            "observations": [
                                {"text": "Unsupported.", "fragment_ids": ["invented"]}
                            ],
                            "questions": [],
                        }
                    )
                }
            }
        ).encode()

    first = update_research_drafts(
        root,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "first.json", maximum_fragments_per_draft=2),
        now=datetime(2026, 8, 22, 22, tzinfo=UTC),
        transport=invalid,
    )
    calls: list[dict[str, object]] = []
    second = update_research_drafts(
        root,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "second.json", maximum_fragments_per_draft=1),
        now=datetime(2026, 8, 22, 23, tzinfo=UTC),
        transport=_transport(calls),
    )

    assert first.summary["attempt_number"] == 1
    assert first.summary["drafts_created"] == 0
    assert second.summary["attempt_number"] == 2
    assert second.summary["maximum_attempts_per_queue"] == 2
    assert second.summary["drafts_created"] == 1
    assert len(calls) == 1
    ledger = (root / "state" / "research_drafts.jsonl").read_text().splitlines()
    assert len(ledger) == 2

    with pytest.raises(ResearchDraftError, match="maximum draft attempts"):
        update_research_drafts(
            root,
            as_of=date(2026, 8, 22),
            config_path=_config(tmp_path / "third.json", fragment_character_limit=401),
            now=datetime(2026, 8, 23, tzinfo=UTC),
            transport=lambda *_: (_ for _ in ()).throw(AssertionError("third model call")),
        )


def test_config_rejects_remote_endpoint(tmp_path: Path) -> None:
    path = _config(tmp_path / "drafts.json", endpoint="https://example.com")

    with pytest.raises(ResearchDraftError, match="loopback"):
        load_research_draft_config(path)


def test_preflight_is_model_free_audited_and_content_idempotent(tmp_path: Path) -> None:
    root, _ = _runtime(tmp_path)
    config = _config(tmp_path / "drafts.json")

    first = preflight_research_drafts(
        root,
        as_of=date(2026, 8, 22),
        config_path=config,
        now=datetime(2026, 8, 22, 22, tzinfo=UTC),
    )
    second = preflight_research_drafts(
        root,
        as_of=date(2026, 8, 22),
        config_path=config,
        now=datetime(2026, 8, 22, 23, tzinfo=UTC),
    )

    assert first.summary["tasks_inspected"] == 1
    assert first.summary["tasks_ready"] == 1
    assert first.summary["tasks_blocked"] == 0
    assert first.summary["model_requests"] == 0
    assert first.summary["external_network_requests"] == 0
    assert second.run_id == first.run_id
    assert second.idempotent_replay is True
    packages = json.loads(
        (first.artifact_dir / "evidence_packages.json").read_text(encoding="utf-8")
    )
    assert packages[0]["relevance"]["status"] == "adequate"
    audit = json.loads((first.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert audit["blocking_checks_passed"] is True


def test_worker_fails_closed_but_preflight_reports_insufficient_relevance(
    tmp_path: Path,
) -> None:
    root, _ = _runtime(tmp_path)
    evidence = next((root / "artifacts" / "research" / "AAPL").glob("*/evidence.csv"))
    _write_evidence(evidence, [_fragment("fragment-risk", text="Supply chain risk remains.")])
    queue = root / "artifacts" / "work" / QUEUE_ID
    tasks = json.loads((queue / "tasks.json").read_text(encoding="utf-8"))
    tasks[0]["evidence_sha256"] = _sha256(evidence)
    _write_json(queue / "tasks.json", tasks)
    config = _config(tmp_path / "drafts.json")

    preflight = preflight_research_drafts(
        root,
        as_of=date(2026, 8, 22),
        config_path=config,
    )
    assert preflight.summary["status"] == "blocked"
    assert preflight.summary["tasks_blocked"] == 1
    assert preflight.summary["model_requests"] == 0
    with pytest.raises(ResearchDraftError, match="relevance gate"):
        update_research_drafts(
            root,
            as_of=date(2026, 8, 22),
            config_path=config,
            transport=lambda *_: (_ for _ in ()).throw(AssertionError("model called")),
        )
