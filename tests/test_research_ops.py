from __future__ import annotations

import csv
import json
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from atlas_finance.documents import EvidenceFragment
from atlas_finance.research_ops import (
    OPS_POLICY,
    ResearchOpsError,
    inspect_research_health,
    load_research_ops_config,
    run_research_operations,
)
from atlas_finance.storage import Warehouse


def _write_config(path: Path, **overrides: object) -> Path:
    payload: dict[str, object] = {
        "schema_version": 1,
        "policy": OPS_POLICY,
        "market_warning_calendar_days": 5,
        "market_blocking_calendar_days": 10,
        "minimum_market_symbols": 5,
        "minimum_free_disk_gb": 0.001,
        "lock_stale_minutes": 30,
    }
    payload.update(overrides)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_inputs(root: Path) -> dict[str, Path]:
    inputs = {
        "operations_config_path": _write_config(root / "research_operations.json"),
        "watchlist_path": root / "watchlist.json",
        "quant_config_path": root / "quant_baseline.json",
        "strategies_path": root / "quant_strategies.json",
        "universe_path": root / "quant_universe.json",
        "capacity_path": root / "quant_capacity.json",
        "evidence_path": root / "quant_evidence.json",
        "forward_validation_path": root / "quant_forward_validation.json",
    }
    for key, path in inputs.items():
        if key != "operations_config_path":
            path.write_text(json.dumps({"fixture": key}), encoding="utf-8")
    return inputs


def _write_shadow_config(path: Path) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "policy": "paper_only_no_broker_no_orders",
                "initial_notional_usd": 100000.0,
                "entry_fee_bps": 5.0,
                "buy_slippage_bps": 2.0,
                "minimum_positions": 3,
                "maximum_position_weight": 0.35,
                "allow_short": False,
                "allow_leverage": False,
                "currency": "USD",
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_decision_config(path: Path) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "policy": "human_forecast_scorekeeping_no_recommendation",
                "calibration_bin_edges": [0.0, 0.5, 1.0],
                "minimum_scored_resolutions": 30,
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_work_config(path: Path) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "policy": "proposal_only_no_autonomous_execution",
                "maximum_tasks_per_snapshot": 50,
                "local_llm_batch_limit": 10,
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_draft_config(path: Path) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "policy": "local_cited_drafts_human_review_only",
                "model": "qwen3:4b",
                "endpoint": "http://127.0.0.1:11434",
                "maximum_drafts_per_run": 1,
                "maximum_fragments_per_draft": 1,
                "fragment_character_limit": 400,
                "request_timeout_seconds": 30,
                "minimum_relevance_score": 4,
                "minimum_question_term_coverage": 0.25,
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_research_question(runtime_root: Path) -> str:
    question = "Which filing excerpt helps explain the equity conflict?"
    research = runtime_root / "artifacts" / "research" / "AAPL" / "research-AAPL-fixture"
    research.mkdir(parents=True)
    (research / "summary.json").write_text(
        json.dumps({"as_of": "2026-08-22", "ticker": "AAPL", "open_questions": [question]}),
        encoding="utf-8",
    )
    fragment = EvidenceFragment(
        fragment_id="fragment-ops",
        document_id="doc-ops",
        ticker="AAPL",
        cik=320193,
        accession_number="0000320193-26-000020",
        form="10-Q",
        filing_date="2026-07-31",
        report_date="2026-06-27",
        document_url="https://www.sec.gov/Archives/aapl.htm",
        source_hash="a" * 64,
        observed_at="2026-08-22T12:00:00+00:00",
        section="Item 1.",
        chunk_index=0,
        char_start=0,
        char_end=40,
        text="The filing excerpt includes equity context.",
        evidence_label="fact_source_reported",
        confidence="high",
    )
    with (research / "evidence.csv").open("w", encoding="utf-8", newline="") as handle:
        row = asdict(fragment)
        writer = csv.DictWriter(handle, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    return question


def _write_market_data(runtime_root: Path, market_date: date, symbols: int = 5) -> None:
    warehouse = Warehouse(runtime_root / "data" / "atlas.duckdb")
    warehouse.initialize()
    rows = [
        (
            f"S{index}",
            market_date,
            100.0,
            101.0,
            99.0,
            100.5,
            100.5,
            1_000_000,
            0.0,
            1.0,
            "USD",
            "adjusted_and_raw",
            "fixture",
            "offline_test",
            f"https://example.invalid/S{index}",
            f"{index + 1:064x}",
            datetime(2026, 8, 22, tzinfo=UTC),
            "next_bar",
            datetime(2026, 8, 22, tzinfo=UTC),
        )
        for index in range(symbols)
    ]
    with duckdb.connect(str(warehouse.path)) as connection:
        connection.executemany(
            """
            INSERT INTO market_prices_eod VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            rows,
        )


def _runner(calls: list[date]):
    def run(_runtime_root: Path, **kwargs: object) -> SimpleNamespace:
        calls.append(kwargs["as_of"])
        return SimpleNamespace(
            run_id="quant-fixture",
            summary={
                "status": "complete",
                "research_ready": True,
                "investment_ready": False,
                "live_trading": False,
            },
        )

    return run


def test_operations_cycle_is_audited_and_idempotent_for_unchanged_inputs(
    tmp_path: Path,
) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of - timedelta(days=1))
    inputs = _write_inputs(tmp_path)
    calls: list[date] = []

    first = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 21, 0, tzinfo=UTC),
        quant_runner=_runner(calls),
        **inputs,
    )
    second = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 21, 5, tzinfo=UTC),
        quant_runner=_runner(calls),
        **inputs,
    )

    assert calls == [as_of]
    assert first.summary["status"] == "complete"
    assert first.summary["research_ready"] is True
    assert first.summary["investment_ready"] is False
    assert first.summary["live_trading"] is False
    assert second.run_id == first.run_id
    assert second.idempotent_replay is True
    assert second.summary["idempotent_replay"] is True
    assert (
        len(
            (tmp_path / "state" / "research_operations.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        == 1
    )
    assert (first.artifact_dir / "manifest.json").is_file()
    assert (tmp_path / "state" / "research_operations_heartbeat.json").is_file()


def test_operations_integrates_empty_shadow_book_without_creating_orders(tmp_path: Path) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)
    shadow = _write_shadow_config(tmp_path / "shadow.json")

    outcome = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 21, 0, tzinfo=UTC),
        quant_runner=_runner([]),
        shadow_portfolio_path=shadow,
        **inputs,
    )

    book = outcome.summary["shadow_portfolio"]
    assert isinstance(book, dict)
    assert book["status"] == "empty"
    assert book["broker_connected"] is False
    assert book["orders_sent"] == 0
    assert outcome.summary["status"] == "complete"
    assert [step["id"] for step in outcome.summary["steps"]] == [
        "preflight",
        "quant_forward_validation",
        "shadow_portfolio",
    ]
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert (
        next(check for check in audit["checks"] if check["id"] == "shadow_orders_absent")["passed"]
        is True
    )


def test_operations_integrates_empty_decision_journal_without_a_conclusion(
    tmp_path: Path,
) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)
    decisions = _write_decision_config(tmp_path / "decisions.json")

    outcome = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 21, 0, tzinfo=UTC),
        quant_runner=_runner([]),
        decision_journal_path=decisions,
        **inputs,
    )

    journal = outcome.summary["decision_journal"]
    assert isinstance(journal, dict)
    assert journal["hypotheses_total"] == 0
    assert journal["automatic_conclusion"] is None
    assert journal["recommendation"] is None
    assert outcome.summary["status"] == "complete"
    assert [step["id"] for step in outcome.summary["steps"]] == [
        "preflight",
        "quant_forward_validation",
        "decision_journal",
    ]
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert (
        next(check for check in audit["checks"] if check["id"] == "decision_conclusion_absent")[
            "passed"
        ]
        is True
    )


def test_operations_builds_proposal_only_work_queue_after_decision_journal(
    tmp_path: Path,
) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)
    decisions = _write_decision_config(tmp_path / "decisions.json")
    work = _write_work_config(tmp_path / "work.json")

    outcome = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 21, 0, tzinfo=UTC),
        quant_runner=_runner([]),
        decision_journal_path=decisions,
        work_queue_path=work,
        **inputs,
    )

    queue = outcome.summary["work_queue"]
    assert isinstance(queue, dict)
    assert queue["tasks_total"] == 1
    assert queue["tasks_executed"] == 0
    assert queue["automatic_execution"] is None
    assert queue["orders_sent"] == 0
    assert [step["id"] for step in outcome.summary["steps"]] == [
        "preflight",
        "quant_forward_validation",
        "decision_journal",
        "research_work_queue",
    ]
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert (
        next(check for check in audit["checks"] if check["id"] == "work_queue_execution_absent")[
            "passed"
        ]
        is True
    )


def test_operations_creates_local_drafts_without_accepting_or_completing_tasks(
    tmp_path: Path,
) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)
    decisions = _write_decision_config(tmp_path / "decisions.json")
    work = _write_work_config(tmp_path / "work.json")
    drafts = _write_draft_config(tmp_path / "drafts.json")
    question = _write_research_question(tmp_path)

    def transport(_url: str, body: bytes, _timeout: float) -> bytes:
        request = json.loads(json.loads(body)["messages"][1]["content"])
        assert request["research_question"] == question
        response = {
            "message": {
                "content": json.dumps(
                    {
                        "overview": "Local unreviewed draft.",
                        "observations": [
                            {
                                "text": "The supplied excerpt contains equity context.",
                                "fragment_ids": ["fragment-ops"],
                            }
                        ],
                        "questions": [],
                    }
                )
            }
        }
        return json.dumps(response).encode()

    outcome = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 21, 0, tzinfo=UTC),
        quant_runner=_runner([]),
        decision_journal_path=decisions,
        work_queue_path=work,
        research_drafts_path=drafts,
        draft_transport=transport,
        **inputs,
    )

    draft_summary = outcome.summary["research_drafts"]
    assert isinstance(draft_summary, dict)
    assert draft_summary["drafts_created"] == 1
    assert draft_summary["review_pending"] == 1
    assert draft_summary["accepted_drafts"] == 0
    assert draft_summary["work_tasks_completed"] == 0
    assert draft_summary["external_network_requests"] == 0
    assert [step["id"] for step in outcome.summary["steps"]] == [
        "preflight",
        "quant_forward_validation",
        "decision_journal",
        "research_work_queue",
        "local_research_drafts",
    ]
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert (
        next(
            check for check in audit["checks"] if check["id"] == "research_drafts_human_review_only"
        )["passed"]
        is True
    )


def test_invalid_forward_ledger_blocks_quant_and_preserves_diagnostics(tmp_path: Path) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)
    ledger = tmp_path / "state" / "quant_forward_validation.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text('{"record_hash":"tampered"}\n', encoding="utf-8")
    calls: list[date] = []

    outcome = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 22, 0, tzinfo=UTC),
        quant_runner=_runner(calls),
        **inputs,
    )

    assert calls == []
    assert outcome.summary["status"] == "blocked"
    alerts = json.loads((outcome.artifact_dir / "alerts.json").read_text(encoding="utf-8"))
    assert {alert["id"] for alert in alerts} == {"forward_ledger_invalid"}
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert audit["blocking_checks_passed"] is False


def test_stale_or_insufficient_market_data_fails_closed(tmp_path: Path) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, date(2026, 8, 1), symbols=4)
    inputs = _write_inputs(tmp_path)
    calls: list[date] = []

    outcome = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 23, 0, tzinfo=UTC),
        quant_runner=_runner(calls),
        **inputs,
    )

    assert calls == []
    assert outcome.summary["status"] == "blocked"
    health = json.loads((outcome.artifact_dir / "health.json").read_text(encoding="utf-8"))
    assert health["market_data"]["status"] == "insufficient"


def test_non_ready_quant_result_cannot_produce_green_operations_status(tmp_path: Path) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)

    def unsafe_result(_runtime_root: Path, **_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            run_id="quant-not-ready",
            summary={
                "status": "incomplete",
                "research_ready": False,
                "investment_ready": False,
                "live_trading": False,
            },
        )

    outcome = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 23, 0, tzinfo=UTC),
        quant_runner=unsafe_result,
        **inputs,
    )

    assert outcome.summary["status"] == "blocked"
    assert outcome.summary["research_ready"] is False
    alerts = json.loads((outcome.artifact_dir / "alerts.json").read_text(encoding="utf-8"))
    assert {alert["id"] for alert in alerts} == {"quant_research_not_ready"}


def test_health_marks_aging_data_as_degraded_without_calling_network(tmp_path: Path) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, date(2026, 8, 16))
    config = load_research_ops_config(_write_config(tmp_path / "ops.json"))

    health = inspect_research_health(tmp_path, as_of=as_of, config=config)

    assert health["status"] == "degraded"
    assert health["market_data"]["age_calendar_days"] == 6
    assert health["forward_ledger"]["status"] == "empty"
    assert health["live_trading"] is False


def test_config_rejects_unknown_fields_and_execution_policy(tmp_path: Path) -> None:
    unknown = _write_config(tmp_path / "unknown.json", broker_enabled=False)
    unsafe = _write_config(tmp_path / "unsafe.json", policy="live_orders")

    with pytest.raises(ResearchOpsError, match="unknown fields"):
        load_research_ops_config(unknown)
    with pytest.raises(ResearchOpsError, match="policy must be"):
        load_research_ops_config(unsafe)


def test_active_lock_prevents_overlapping_cycles(tmp_path: Path) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)
    lock = tmp_path / "state" / "research_operations.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(
        json.dumps({"token": "active", "started_at": "2026-08-22T22:55:00+00:00"}),
        encoding="utf-8",
    )

    with pytest.raises(ResearchOpsError, match="another research-operations cycle"):
        run_research_operations(
            tmp_path,
            as_of=as_of,
            now=datetime(2026, 8, 22, 23, 0, tzinfo=UTC),
            quant_runner=_runner([]),
            **inputs,
        )


def test_stale_lock_is_archived_before_a_safe_cycle(tmp_path: Path) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)
    lock = tmp_path / "state" / "research_operations.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(
        json.dumps({"token": "stale", "started_at": "2026-08-22T20:00:00+00:00"}),
        encoding="utf-8",
    )

    outcome = run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 23, 0, tzinfo=UTC),
        quant_runner=_runner([]),
        **inputs,
    )

    assert outcome.summary["stale_lock_recovered"] is True
    assert len(list((tmp_path / "state" / "stale_locks").glob("*.json"))) == 1


def test_tampered_operations_ledger_fails_closed(tmp_path: Path) -> None:
    as_of = date(2026, 8, 22)
    _write_market_data(tmp_path, as_of)
    inputs = _write_inputs(tmp_path)
    run_research_operations(
        tmp_path,
        as_of=as_of,
        now=datetime(2026, 8, 22, 22, 0, tzinfo=UTC),
        quant_runner=_runner([]),
        **inputs,
    )
    ledger = tmp_path / "state" / "research_operations.jsonl"
    record = json.loads(ledger.read_text(encoding="utf-8"))
    record["status"] = "complete_after_tamper"
    ledger.write_text(json.dumps(record) + "\n", encoding="utf-8")

    with pytest.raises(ResearchOpsError, match="record hash is invalid"):
        run_research_operations(
            tmp_path,
            as_of=as_of,
            now=datetime(2026, 8, 23, 22, 0, tzinfo=UTC),
            quant_runner=_runner([]),
            **inputs,
        )
