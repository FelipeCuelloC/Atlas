from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from atlas_finance.research_work_queue import (
    ResearchWorkQueueError,
    update_research_work_queue,
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _config(path: Path, *, maximum: int = 20, local_limit: int = 5) -> Path:
    _write_json(
        path,
        {
            "schema_version": 1,
            "policy": "proposal_only_no_autonomous_execution",
            "maximum_tasks_per_snapshot": maximum,
            "local_llm_batch_limit": local_limit,
        },
    )
    return path


def _sources(root: Path) -> None:
    operations = root / "artifacts" / "operations" / "ops-20260822"
    _write_json(operations / "summary.json", {"as_of": "2026-08-22"})
    _write_json(
        operations / "alerts.json",
        [{"severity": "critical", "message": "Repair the ledger", "action": "Review hashes"}],
    )
    daily = root / "artifacts" / "daily" / "daily-20260822"
    _write_json(daily / "daily.json", {"summary": {"as_of": "2026-08-22"}})
    _write_json(
        daily / "tasks.json",
        [{"ticker": "AAPL", "priority": "high", "task": "Review a filing gap"}],
    )
    research = root / "artifacts" / "research" / "AAPL" / "research-AAPL-20260822"
    _write_json(
        research / "summary.json",
        {
            "as_of": "2026-08-22",
            "ticker": "AAPL",
            "open_questions": ["Clarify a source conflict", "Clarify a source conflict"],
        },
    )
    shadow = root / "artifacts" / "shadow" / "shadow-20260822"
    _write_json(
        shadow / "summary.json",
        {"as_of": "2026-08-22", "awaiting_entry_accounts": 1},
    )
    decisions = root / "artifacts" / "decisions" / "decisions-20260822"
    _write_json(decisions / "summary.json", {"as_of": "2026-08-22", "hypotheses_total": 0})


def test_queue_collects_deduplicated_tasks_without_executing_them(tmp_path: Path) -> None:
    _sources(tmp_path)

    outcome = update_research_work_queue(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "work.json"),
        now=datetime(2026, 8, 22, 21, tzinfo=UTC),
    )

    assert outcome.summary["tasks_total"] == 5
    assert outcome.summary["local_llm_candidates"] == 1
    assert outcome.summary["tasks_executed"] == 0
    assert outcome.summary["network_requests"] == 0
    assert outcome.summary["orders_sent"] == 0
    tasks = json.loads((outcome.artifact_dir / "tasks.json").read_text(encoding="utf-8"))
    assert len({task["task_id"] for task in tasks}) == 5
    assert all(task["automatic_execution"] is False for task in tasks)
    assert all(task["human_review_required"] is True for task in tasks)
    assert all(task["broker_access_allowed"] is False for task in tasks)
    local = next(task for task in tasks if task["capability"] == "local_llm_cited_draft")
    assert local["delegable_to_local_model"] is True
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert audit["blocking_checks_passed"] is True


def test_task_limit_is_explicit_and_reports_dropped_tasks(tmp_path: Path) -> None:
    _sources(tmp_path)

    outcome = update_research_work_queue(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "work.json", maximum=2, local_limit=1),
    )

    assert outcome.summary["tasks_total"] == 2
    assert outcome.summary["tasks_dropped_by_limit"] == 3


def test_future_sources_do_not_enter_historical_queue(tmp_path: Path) -> None:
    old = tmp_path / "artifacts" / "research" / "AAPL" / "research-AAPL-20260822"
    _write_json(
        old / "summary.json",
        {"as_of": "2026-08-22", "ticker": "AAPL", "open_questions": ["Known question"]},
    )
    future = tmp_path / "artifacts" / "research" / "AAPL" / "research-AAPL-20270101"
    _write_json(
        future / "summary.json",
        {"as_of": "2027-01-01", "ticker": "AAPL", "open_questions": ["Future question"]},
    )

    outcome = update_research_work_queue(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "work.json"),
    )

    tasks = json.loads((outcome.artifact_dir / "tasks.json").read_text(encoding="utf-8"))
    assert [task["title"] for task in tasks] == ["Known question"]


def test_queue_is_idempotent_and_same_cut_revision_fails_closed(tmp_path: Path) -> None:
    _sources(tmp_path)
    config = _config(tmp_path / "work.json")
    first = update_research_work_queue(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=config,
        now=datetime(2026, 8, 22, 21, tzinfo=UTC),
    )
    second = update_research_work_queue(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=config,
        now=datetime(2026, 8, 22, 22, tzinfo=UTC),
    )

    assert second.run_id == first.run_id
    assert second.idempotent_replay is True
    assert len((tmp_path / "state" / "research_work_queue.jsonl").read_text().splitlines()) == 1

    alerts = tmp_path / "artifacts" / "operations" / "ops-20260822" / "alerts.json"
    _write_json(alerts, [{"severity": "warning", "message": "Changed", "action": "Review"}])
    with pytest.raises(ResearchWorkQueueError, match="different research work queue"):
        update_research_work_queue(
            tmp_path,
            as_of=date(2026, 8, 22),
            config_path=config,
        )


def test_tampered_work_ledger_fails_closed(tmp_path: Path) -> None:
    _sources(tmp_path)
    config = _config(tmp_path / "work.json")
    update_research_work_queue(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=config,
    )
    ledger = tmp_path / "state" / "research_work_queue.jsonl"
    record = json.loads(ledger.read_text(encoding="utf-8"))
    record["tasks_executed"] = 1
    ledger.write_text(json.dumps(record) + "\n", encoding="utf-8")

    with pytest.raises(ResearchWorkQueueError, match="record hash"):
        update_research_work_queue(
            tmp_path,
            as_of=date(2026, 8, 23),
            config_path=config,
        )


def test_config_rejects_batch_limit_above_queue_limit(tmp_path: Path) -> None:
    with pytest.raises(ResearchWorkQueueError, match="batch_limit"):
        update_research_work_queue(
            tmp_path,
            as_of=date(2026, 8, 22),
            config_path=_config(tmp_path / "work.json", maximum=2, local_limit=3),
        )
