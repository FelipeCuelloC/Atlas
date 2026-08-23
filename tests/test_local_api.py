from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from functools import partial
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from atlas_finance.frontend_data import (
    AtlasReadModel,
    FrontendDataNotFound,
    FrontendDataRequestError,
)
from atlas_finance.local_api import (
    AtlasApiRouter,
    AtlasRequestHandler,
    LocalApiError,
    serve_local_api,
)

RUN_ID = "quant-20260101T000000000000Z-1234abcd"


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _runtime_fixture(root: Path) -> Path:
    (root / "data").mkdir(parents=True)
    (root / "data" / "atlas.duckdb").write_bytes(b"fixture")
    _write_json(
        root / "terminal" / "terminal.json",
        {
            "generated_at": "2026-01-01T00:00:00Z",
            "watchlist": ["AAPL"],
            "dossiers_ready": 1,
            "research_ready": 1,
            "research_partial": 0,
            "open_alerts": 0,
            "companies": [
                {
                    "ticker": "AAPL",
                    "company_name": "Apple Inc.",
                    "research_readiness": "research_grade",
                }
            ],
            "live_trading": False,
        },
    )
    research = root / "artifacts" / "research" / "AAPL" / "research-AAPL-20260101Z"
    _write_json(research / "summary.json", {"ticker": "AAPL", "readiness": "research_grade"})
    _write_json(research / "alerts.json", [])
    _write_json(research / "thesis.json", {"status": "draft_needs_human_review"})
    (research / "market_prices.csv").write_text(
        "date,symbol,adjusted_close\n"
        "2025-12-29,AAPL,100\n"
        "2025-12-30,AAPL,101\n"
        "2025-12-31,AAPL,102\n",
        encoding="utf-8",
    )
    (research / "evidence.csv").write_text(
        "observed_at,concept,value\n"
        "2026-01-01T00:00:00+00:00,Revenue,100\n",
        encoding="utf-8",
    )
    quant = root / "artifacts" / "quant" / RUN_ID
    summary = {
        "run_id": RUN_ID,
        "status": "complete",
        "strategy": "fixture_factor",
        "as_of": "2025-12-31",
        "universe": ["AAPL"],
        "research_ready": True,
        "investment_ready": False,
        "live_trading": False,
        "factor_metrics": {"cagr": 0.1, "max_drawdown": -0.2},
    }
    _write_json(quant / "summary.json", summary)
    _write_json(quant / "metrics.json", {"fixture_factor": summary["factor_metrics"]})
    _write_json(quant / "validation.json", {"folds": 2, "errors": []})
    _write_json(quant / "stress_tests.json", {"base_cost": {"cagr": 0.1}})
    _write_json(quant / "audit.json", {"status": "complete"})
    _write_json(quant / "latest_portfolio.json", {"status": "research_only"})
    _write_json(
        quant / "manifest.json",
        {"data_sha256": "a" * 64, "core_fingerprint": "b" * 64},
    )
    _write_json(quant / "config.json", {"schema_version": 1})
    _write_json(quant / "dataset_manifest.json", {"rows": 3})
    _write_json(quant / "strategy_registry.json", {"strategies": []})
    _write_json(quant / "tournament.json", {"automatic_winner": None})
    _write_json(quant / "monitoring.json", {"status": "baseline_established"})
    _write_json(
        quant / "universe_contract.json",
        {"membership_mode": "current_snapshot_backfill", "survivorship_controlled": False},
    )
    _write_json(
        quant / "capacity.json",
        {"status": "complete", "automatic_aum": None, "recommendation": None},
    )
    _write_json(
        quant / "evidence_contract.json",
        {"registration_status": "retrospective_not_preregistered"},
    )
    _write_json(
        quant / "statistical_evidence.json",
        {"status": "complete", "automatic_selection": None, "recommendation": None},
    )
    _write_json(
        quant / "forward_validation.json",
        {"status": "tracking", "ledger_records": 1, "automatic_promotion": None},
    )
    _write_json(
        quant / "forward_record.json",
        {"forecast_id": "forward-2026-01-01-fixture", "live_trading": False},
    )
    (quant / "equity.csv").write_text(
        "date,net_return,equity\n2025-12-30,0.01,1.01\n2025-12-31,0.02,1.0302\n",
        encoding="utf-8",
    )
    (quant / "strategy_comparison.csv").write_text(
        "strategy_id,status,sharpe_zero_risk_free\nfixture_factor,complete,0.8\n",
        encoding="utf-8",
    )
    (quant / "capacity_summary.csv").write_text(
        "strategy_id,aum_usd,status,max_participation_rate\n"
        "fixture_factor,100000,complete,0.001\n",
        encoding="utf-8",
    )
    (quant / "statistical_evidence_summary.csv").write_text(
        "strategy_id,status,oos_observations,deflated_sharpe_probability\n"
        "fixture_factor,complete,504,0.91\n",
        encoding="utf-8",
    )
    (quant / "forward_evaluations.csv").write_text(
        "forecast_id,horizon_sessions,status,sessions_available,sessions_required\n"
        "forward-2026-01-01-fixture,21,pending,0,21\n",
        encoding="utf-8",
    )
    _write_json(
        root / "artifacts" / "audits" / "audit-stage2-20260101Z" / "audit.json",
        {"status": "complete", "live_trading": False},
    )
    _write_json(
        root / "artifacts" / "daily" / "daily-20260101Z" / "daily.json",
        {"run_id": "daily-20260101Z", "status": "complete", "live_trading": False},
    )
    operations = root / "artifacts" / "operations" / "ops-20260101T010000000000Z-fixture"
    operations_summary = {
        "run_id": operations.name,
        "status": "complete",
        "as_of": "2026-01-01",
        "alerts": {"total": 0, "critical": 0, "warning": 0, "info": 0},
        "research_ready": True,
        "investment_ready": False,
        "live_trading": False,
        "shadow_portfolio": {
            "status": "tracking",
            "accounts": 1,
            "active_accounts": 0,
            "awaiting_entry_accounts": 1,
            "initial_notional_usd": 100000.0,
            "orders_sent": 0,
            "broker_connected": False,
        },
    }
    _write_json(operations / "summary.json", operations_summary)
    _write_json(
        operations / "health.json",
        {"status": "healthy", "market_data": {"latest_date": "2025-12-31"}},
    )
    _write_json(operations / "alerts.json", [])
    _write_json(operations / "audit.json", {"blocking_checks_passed": True})
    _write_json(operations / "manifest.json", {"artifact_sha256": {}})
    shadow = root / "artifacts" / "shadow" / "shadow-20260101T010000000000Z-fixture"
    shadow_summary = {
        "run_id": shadow.name,
        "status": "tracking",
        "as_of": "2026-01-01",
        "accounts": 1,
        "active_accounts": 0,
        "awaiting_entry_accounts": 1,
        "initial_notional_usd": 100000.0,
        "broker_connected": False,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(shadow / "summary.json", shadow_summary)
    _write_json(
        shadow / "accounts.json",
        [{"account_id": "shadow-fixture", "status": "awaiting_entry", "orders_sent": 0}],
    )
    _write_json(shadow / "audit.json", {"blocking_checks_passed": True})
    _write_json(shadow / "manifest.json", {"artifact_sha256": {}})
    decisions = root / "artifacts" / "decisions" / "decisions-20260101T010000000000Z-fixture"
    decision_summary = {
        "run_id": decisions.name,
        "status": "complete",
        "as_of": "2026-01-01",
        "hypotheses_total": 2,
        "open_hypotheses": 1,
        "resolved_hypotheses": 1,
        "scored_resolutions": 1,
        "sample_status": "insufficient_resolved_sample",
        "mean_brier_score": 0.04,
        "calibration_claim": None,
        "automatic_conclusion": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(decisions / "summary.json", decision_summary)
    _write_json(
        decisions / "hypotheses.json",
        [{"hypothesis_id": "fixture", "ticker": "AAPL", "scorable": True}],
    )
    _write_json(
        decisions / "calibration.json",
        {"scored_resolutions": 1, "sample_threshold_met": False, "calibration_claim": None},
    )
    _write_json(decisions / "audit.json", {"blocking_checks_passed": True})
    _write_json(decisions / "manifest.json", {"artifact_sha256": {}})
    work = root / "artifacts" / "work" / "work-20260101T010000000000Z-fixture"
    work_summary = {
        "run_id": work.name,
        "status": "complete",
        "policy": "proposal_only_no_autonomous_execution",
        "as_of": "2026-01-01",
        "tasks_total": 3,
        "priority": {"high": 1, "medium": 1, "low": 1},
        "capabilities": {
            "human_review": 1,
            "local_llm_cited_draft": 1,
            "system_wait": 1,
        },
        "local_llm_candidates": 1,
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
    }
    _write_json(work / "summary.json", work_summary)
    _write_json(
        work / "tasks.json",
        [
            {
                "task_id": "task-fixture",
                "status": "proposed",
                "priority": "medium",
                "source_kind": "research_question",
                "ticker": "AAPL",
                "title": "Verify a filing gap",
                "capability": "local_llm_cited_draft",
                "human_review_required": True,
                "automatic_execution": False,
            }
        ],
    )
    _write_json(work / "sources.json", [{"artifact": "fixture", "sha256": "abc"}])
    _write_json(work / "audit.json", {"blocking_checks_passed": True})
    _write_json(work / "manifest.json", {"artifact_sha256": {}})
    return root


def test_read_model_projects_status_watchlist_and_company(tmp_path: Path) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    health = model.health()
    status = model.status()
    watchlist = model.watchlist()
    company = model.company("aapl")

    assert health["status"] == "ready"
    assert health["live_trading"] is False
    assert status["system"]["investment_ready"] is False
    assert status["quant"]["run_id"] == RUN_ID
    assert status["operations"]["status"] == "complete"
    assert status["shadow"]["orders_sent"] == 0
    assert status["decision_journal"]["calibration_claim"] is None
    assert status["work_queue"]["tasks_executed"] == 0
    assert watchlist["summary"]["research_ready"] == 1
    assert watchlist["companies"][0]["ticker"] == "AAPL"
    assert company["ticker"] == "AAPL"
    assert company["recommendation"] is None
    assert set(company["resources"]) == {"market", "evidence", "alerts", "thesis"}


def test_company_tables_are_paginated_and_json_arrays_are_supported(tmp_path: Path) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    market = model.company_resource("AAPL", "market", offset=1, limit=1)
    evidence = model.company_resource("AAPL", "evidence")
    alerts = model.company_resource("AAPL", "alerts")

    assert market["meta"] == {
        "total": 3,
        "offset": 1,
        "limit": 1,
        "returned": 1,
        "has_more": True,
    }
    assert market["data"][0]["date"] == "2025-12-30"
    assert evidence["data"][0]["observed_at"] == "2026-01-01T00:00:00+00:00"
    assert alerts["data"] == []
    with pytest.raises(FrontendDataRequestError, match="between 1"):
        model.company_resource("AAPL", "market", limit=0)
    with pytest.raises(FrontendDataNotFound, match="invalid ticker"):
        model.company("../AAPL")


def test_quant_registry_detail_and_tables_share_one_run_contract(tmp_path: Path) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    registry = model.quant_runs()
    detail = model.quant_run(RUN_ID)
    equity = model.quant_table(RUN_ID, "equity", limit=1)
    comparison = model.quant_table(RUN_ID, "strategy-comparison", limit=10)
    capacity = model.quant_table(RUN_ID, "capacity-summary", limit=10)
    evidence = model.quant_table(RUN_ID, "statistical-evidence", limit=10)
    forward = model.quant_table(RUN_ID, "forward-evaluations", limit=10)

    assert registry["count"] == 1
    assert registry["runs"][0]["run_id"] == RUN_ID
    assert registry["runs"][0]["data_sha256"] == "a" * 64
    assert detail["summary"]["run_id"] == RUN_ID
    assert detail["investment_ready"] is False
    assert detail["tables"] == [
        "equity",
        "strategy-comparison",
        "capacity-summary",
        "statistical-evidence",
        "forward-evaluations",
    ]
    assert detail["monitoring"]["status"] == "baseline_established"
    assert detail["universe_contract"]["survivorship_controlled"] is False
    assert detail["capacity"]["automatic_aum"] is None
    assert detail["statistical_evidence"]["automatic_selection"] is None
    assert detail["forward_validation"]["automatic_promotion"] is None
    assert equity["meta"]["total"] == 2
    assert equity["data"][0]["equity"] == 1.01
    assert comparison["data"][0]["strategy_id"] == "fixture_factor"
    assert capacity["data"][0]["max_participation_rate"] == 0.001
    assert evidence["data"][0]["deflated_sharpe_probability"] == 0.91
    assert forward["data"][0]["sessions_required"] == 21


def test_operations_projection_exposes_health_alerts_and_history(tmp_path: Path) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    latest = model.latest_operations()
    history = model.operations_runs()

    assert latest["summary"]["status"] == "complete"
    assert latest["health"]["status"] == "healthy"
    assert latest["alerts"] == []
    assert latest["audit"]["blocking_checks_passed"] is True
    assert latest["live_trading"] is False
    assert history["count"] == 1
    assert history["runs"][0]["as_of"] == "2026-01-01"


def test_daily_automation_projection_flattens_the_persisted_summary(tmp_path: Path) -> None:
    root = _runtime_fixture(tmp_path)
    nested = root / "artifacts" / "daily" / "daily-20260102Z" / "daily.json"
    _write_json(
        nested,
        {
            "summary": {
                "run_id": "daily-20260102Z",
                "as_of": "2026-01-02",
                "tickers": 10,
                "live_trading": False,
            },
            "results": [],
        },
    )

    history = AtlasReadModel(root).automation_runs()

    assert history["runs"][0]["as_of"] == "2026-01-02"
    assert history["runs"][0]["tickers"] == 10
    assert "summary" not in history["runs"][0]


def test_shadow_projection_is_paper_only_and_exposes_reconciled_accounts(
    tmp_path: Path,
) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    latest = model.latest_shadow()
    history = model.shadow_runs()

    assert latest["summary"]["awaiting_entry_accounts"] == 1
    assert latest["accounts"][0]["status"] == "awaiting_entry"
    assert latest["broker_connected"] is False
    assert latest["orders_sent"] == 0
    assert history["count"] == 1
    assert history["runs"][0]["investment_ready"] is False


def test_decision_projection_exposes_scores_without_a_calibration_claim(
    tmp_path: Path,
) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    latest = model.latest_decisions()
    history = model.decision_runs()

    assert latest["summary"]["mean_brier_score"] == 0.04
    assert latest["hypotheses"][0]["ticker"] == "AAPL"
    assert latest["calibration"]["sample_threshold_met"] is False
    assert latest["calibration_claim"] is None
    assert latest["recommendation"] is None
    assert history["count"] == 1


def test_work_queue_projection_exposes_proposals_without_executing_them(
    tmp_path: Path,
) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    latest = model.latest_work()
    history = model.work_runs()

    assert latest["summary"]["tasks_total"] == 3
    assert latest["tasks"][0]["capability"] == "local_llm_cited_draft"
    assert latest["tasks"][0]["automatic_execution"] is False
    assert latest["tasks_executed"] == 0
    assert latest["automatic_execution"] is None
    assert latest["orders_sent"] == 0
    assert history["count"] == 1
    assert history["runs"][0]["local_llm_candidates"] == 1


def test_router_returns_stable_errors_and_contract(tmp_path: Path) -> None:
    router = AtlasApiRouter(AtlasReadModel(_runtime_fixture(tmp_path)))

    contract = router.dispatch("/api")
    missing = router.dispatch("/api/companies/UNKNOWN")
    invalid_limit = router.dispatch("/api/quant/runs", {"limit": ["many"]})

    assert contract.status == HTTPStatus.OK
    assert contract.payload["read_only"] is True
    assert "GET /api/work/latest" in contract.payload["endpoints"]
    assert missing.status == HTTPStatus.NOT_FOUND
    assert missing.payload["error"]["code"] == "not_found"
    assert invalid_limit.status == HTTPStatus.BAD_REQUEST
    assert invalid_limit.payload["error"]["code"] == "invalid_request"


def test_http_gateway_allows_declared_local_origin_and_rejects_writes(tmp_path: Path) -> None:
    router = AtlasApiRouter(AtlasReadModel(_runtime_fixture(tmp_path)))
    handler = partial(
        AtlasRequestHandler,
        router=router,
        allowed_origins=("http://localhost:5173",),
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        request = urllib.request.Request(
            base + "/api/health", headers={"Origin": "http://localhost:5173"}
        )
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.load(response)
            assert response.status == HTTPStatus.OK
            assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
            assert payload["research_only"] is True

        post = urllib.request.Request(base + "/api/status", data=b"{}", method="POST")
        with pytest.raises(urllib.error.HTTPError) as post_error:
            urllib.request.urlopen(post, timeout=3)
        assert post_error.value.code == HTTPStatus.METHOD_NOT_ALLOWED

        denied = urllib.request.Request(
            base + "/api/status", headers={"Origin": "https://example.com"}
        )
        with pytest.raises(urllib.error.HTTPError) as origin_error:
            urllib.request.urlopen(denied, timeout=3)
        assert origin_error.value.code == HTTPStatus.FORBIDDEN
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_server_refuses_non_loopback_binding(tmp_path: Path) -> None:
    with pytest.raises(LocalApiError, match="loopback"):
        serve_local_api(tmp_path, host="0.0.0.0")


def test_cancelled_browser_response_does_not_emit_server_error() -> None:
    class AbortedWriter:
        def write(self, _body: bytes) -> None:
            raise ConnectionAbortedError("browser cancelled stale GET")

    class FakeHandler:
        wfile = AbortedWriter()

        def send_response(self, _status: int) -> None:
            return

        def _send_common_headers(self, *, content_length: int) -> None:
            assert content_length > 0

        def send_header(self, _name: str, _value: str) -> None:
            return

        def end_headers(self) -> None:
            return

    AtlasRequestHandler._send_json(  # type: ignore[arg-type]
        FakeHandler(), HTTPStatus.OK, {"status": "ready"}
    )
