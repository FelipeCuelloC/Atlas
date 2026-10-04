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
WORLD_RUN_ID = "world-20260101T000000000000Z-2345bcde"
WORLD_AGENT_RUN_ID = "world-agents-20260101T000000000000Z-3456cdef"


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
        "observed_at,concept,value\n2026-01-01T00:00:00+00:00,Revenue,100\n",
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
        "strategy_id,aum_usd,status,max_participation_rate\nfixture_factor,100000,complete,0.001\n",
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
    world = root / "artifacts" / "world" / WORLD_RUN_ID
    world_summary = {
        "run_id": WORLD_RUN_ID,
        "status": "complete",
        "observed_at": "2026-01-01T00:00:00+00:00",
        "counts": {
            "sources": 4,
            "entities": 3,
            "relations": 2,
            "events": 1,
            "trade_flows": 1,
            "exposures": 2,
        },
        "providers": ["gdelt", "un_comtrade", "wikidata", "world_bank"],
        "blocking_checks_passed": True,
        "research_ready": True,
        "research_only": True,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
        "orders_sent": 0,
    }
    _write_json(world / "summary.json", world_summary)
    _write_json(world / "audit.json", {"status": "complete", "blocking_checks_passed": True})
    _write_json(world / "manifest.json", {"artifact_sha256": {}})
    _write_json(world / "config.json", {"schema_version": 1})
    (world / "sources.csv").write_text(
        "source_id,provider,source_url\nsource:1,gdelt,https://example.test/event\n",
        encoding="utf-8",
    )
    (world / "entities.csv").write_text(
        "entity_id,entity_name,entity_type\ncountry:USA,United States,country\n",
        encoding="utf-8",
    )
    (world / "relations.csv").write_text(
        "relation_id,subject_id,object_id,predicate\nrelation:1,country:USA,company:1,located_in\n",
        encoding="utf-8",
    )
    (world / "events.csv").write_text(
        "event_id,event_time,event_type,severity,title,tone,source_url\n"
        "event:1,2025-12-31T00:00:00Z,policy,0.8,Policy event,-1.0,"
        "https://example.test/event\n",
        encoding="utf-8",
    )
    (world / "event_links.csv").write_text(
        "event_id,entity_id,role\nevent:1,country:USA,location\n",
        encoding="utf-8",
    )
    (world / "macro_observations.csv").write_text(
        "country_iso3,indicator_id,period,value\nUSA,NY.GDP.MKTP.CD,2024,100\n",
        encoding="utf-8",
    )
    (world / "trade_flows.csv").write_text(
        "reporter_iso3,partner_iso3,commodity_code,commodity_name,period,"
        "bilateral_value_usd,bilateral_share,confidence,status\n"
        "USA,CHN,8542,Integrated circuits,2024,1000000,0.2,0.6,available\n",
        encoding="utf-8",
    )
    (world / "exposures.csv").write_text(
        "entity_id,event_id,exposure_score,polarity,minimum_depth\n"
        "company:1,event:1,0.4,adverse,1\n",
        encoding="utf-8",
    )
    (world / "exposure_paths.csv").write_text(
        "entity_id,event_id,path_score,depth\ncompany:1,event:1,0.4,1\n",
        encoding="utf-8",
    )
    (world / "entity_risk_summary.csv").write_text(
        "entity_id,entity_name,entity_type,event_count,adverse_exposure,"
        "opportunity_exposure,net_pressure,maximum_single_exposure,top_event_id,as_of\n"
        "company:1,Fixture Company,company,1,0.4,0.0,0.4,0.4,event:1,"
        "2026-01-01T00:00:00Z\n",
        encoding="utf-8",
    )
    world_agents = root / "artifacts" / "world_agents" / WORLD_AGENT_RUN_ID
    agent_summary = {
        "run_id": WORLD_AGENT_RUN_ID,
        "world_run_id": WORLD_RUN_ID,
        "status": "complete",
        "agents": 4,
        "proposals": 4,
        "evidence_items": 32,
        "model_requests": 4,
        "model_successes": 4,
        "model_failures": 0,
        "human_review_required": True,
        "accepted_proposals": 0,
        "work_completed": 0,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(world_agents / "summary.json", agent_summary)
    _write_json(
        world_agents / "proposals.json",
        [
            {
                "proposal_id": "proposal:1",
                "agent_id": "geopolitical_risk",
                "agent_name": "Geopolitical Risk Analyst",
                "status": "proposed_for_review",
                "overview": "Review the sealed evidence.",
                "evidence_ids": ["world_evidence:1"],
                "human_review_required": True,
                "accepted": False,
                "work_completed": False,
                "recommendation": None,
            }
        ],
    )
    _write_json(world_agents / "evidence_packages.json", [{"agent_id": "geopolitical_risk"}])
    _write_json(world_agents / "audit.json", {"status": "complete", "blocking_checks_passed": True})
    _write_json(world_agents / "manifest.json", {"artifact_sha256": {}})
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
    paper_run_id = "paper-sessions-20260101T010000000000Z-empty"
    continuity_run_id = "continuity-20260101T010000000000Z-fixture"
    reconciliation_run_id = "paper-reconcile-20260101T010000000000Z-fixture"
    control_run_id = "controls-20260101T010000000000Z-fixture"
    promotion_run_id = "promotion-20260101T010000000000Z-fixture"
    phase4_run_id = "phase4-20260101T010000000000Z-fixture"
    paper = root / "artifacts" / "paper_sessions" / paper_run_id
    continuity = root / "artifacts" / "session_continuity" / continuity_run_id
    reconciliation = root / "artifacts" / "paper_reconciliation" / reconciliation_run_id
    controls = root / "artifacts" / "control_plane" / control_run_id
    promotion = root / "artifacts" / "promotion_gate" / promotion_run_id
    phase4 = root / "artifacts" / "phase4" / phase4_run_id
    _write_json(
        paper / "summary.json",
        {
            "run_id": paper_run_id,
            "status": "tracking",
            "distinct_market_sessions": 0,
            "prospective_eligible_sessions": 0,
            "minimum_mature_sessions": 63,
            "minimum_mature_forecasts": 3,
            "orders_sent": 0,
        },
    )
    _write_json(
        reconciliation / "summary.json",
        {
            "run_id": reconciliation_run_id,
            "status": "reconciled",
            "blocking_checks_passed": True,
            "discrepancies": 0,
        },
    )
    _write_json(
        continuity / "summary.json",
        {
            "run_id": continuity_run_id,
            "status": "continuous",
            "expected_sessions": 0,
            "captured_eligible_sessions": 0,
            "missing_sessions": 0,
            "market_data_gap_sessions": 0,
            "capture_rate": 1.0,
            "blocking_checks_passed": True,
            "orders_sent": 0,
        },
    )
    _write_json(
        controls / "summary.json",
        {
            "run_id": control_run_id,
            "status": "allowed",
            "paper_operation_permitted": True,
            "paper_kill_switch_engaged": False,
            "hard_limits_passed": True,
            "breaches": 0,
            "live_execution_enabled": False,
        },
    )
    _write_json(controls / "breaches.json", [])
    _write_json(
        controls / "permissions.json",
        {"risk_officer": ["release_paper_kill_switch_with_explicit_confirmation"]},
    )
    _write_json(
        controls / "operator_identity.json",
        {
            "status": "enrollment_required",
            "chain_verified": True,
            "roles": {},
            "roles_ready_for_pilot_review": False,
        },
    )
    _write_json(
        promotion / "summary.json",
        {
            "run_id": promotion_run_id,
            "status": "collecting_evidence",
            "eligible_sessions": 0,
            "mature_forecasts": 0,
            "evidence_ready": False,
            "approvals_complete": False,
            "pilot_review_ready": False,
            "pilot_authorized": False,
            "automatic_promotion": False,
        },
    )
    _write_json(
        promotion / "requirements.json",
        [
            {
                "id": "mature_paper_forecasts",
                "passed": False,
                "required": 3,
                "actual": 0,
            }
        ],
    )
    components = {
        "shadow_run_id": shadow.name,
        "paper_session_run_id": paper_run_id,
        "continuity_run_id": continuity_run_id,
        "reconciliation_run_id": reconciliation_run_id,
        "control_run_id": control_run_id,
        "promotion_run_id": promotion_run_id,
    }
    _write_json(
        phase4 / "summary.json",
        {
            "run_id": phase4_run_id,
            "status": "collecting_evidence",
            "as_of": "2026-01-01",
            "paper_sessions": 0,
            "prospective_eligible_sessions": 0,
            "reconciliation_passed": True,
            "paper_operation_permitted": True,
            "pilot_review_ready": False,
            "pilot_authorized": False,
            "orders_sent": 0,
            **components,
        },
    )
    _write_json(phase4 / "components.json", components)
    _write_json(phase4 / "audit.json", {"blocking_checks_passed": True})
    _write_json(phase4 / "manifest.json", {"artifact_sha256": {}})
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
    drafts = root / "artifacts" / "drafts" / "drafts-20260101T010000000000Z-fixture"
    draft_summary = {
        "run_id": drafts.name,
        "status": "complete",
        "policy": "local_cited_drafts_human_review_only",
        "as_of": "2026-01-01",
        "queue_run_id": work.name,
        "model": "qwen3:4b",
        "endpoint_scope": "loopback_only",
        "delegable_tasks_available": 1,
        "tasks_selected": 1,
        "model_requests": 1,
        "drafts_created": 1,
        "drafts_rejected": 0,
        "review_pending": 1,
        "accepted_drafts": 0,
        "work_tasks_completed": 0,
        "loopback_requests": 1,
        "external_network_requests": 0,
        "code_changes": 0,
        "credentials_used": False,
        "broker_connected": False,
        "orders_sent": 0,
        "automatic_acceptance": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(drafts / "summary.json", draft_summary)
    _write_json(
        drafts / "drafts.json",
        [
            {
                "task_id": "task-fixture",
                "ticker": "AAPL",
                "research_question": "Verify a filing gap",
                "status": "draft_unreviewed",
                "model": "qwen3:4b",
                "overview": "A local cited draft.",
                "observations": [{"text": "A cited observation.", "fragment_ids": ["fragment-1"]}],
                "questions": [],
                "review_status": "pending_human_review",
                "human_review_required": True,
                "accepted": False,
                "work_task_completed": False,
                "automatic_execution": False,
                "recommendation": None,
            }
        ],
    )
    _write_json(drafts / "errors.json", [])
    _write_json(drafts / "audit.json", {"blocking_checks_passed": True})
    _write_json(drafts / "manifest.json", {"artifact_sha256": {}})
    preflight = root / "artifacts" / "draft-preflight" / "preflight-20260101-fixture"
    preflight_summary = {
        "run_id": preflight.name,
        "status": "ready",
        "policy": "deterministic_evidence_relevance_preflight_only",
        "as_of": "2026-01-01",
        "generated_at": "2026-01-01T01:30:00+00:00",
        "queue_run_id": work.name,
        "tasks_inspected": 1,
        "tasks_ready": 1,
        "tasks_blocked": 0,
        "average_question_term_coverage": 1.0,
        "minimum_question_term_coverage_observed": 1.0,
        "best_relevance_score_observed": 12,
        "model_requests": 0,
        "external_network_requests": 0,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(preflight / "summary.json", preflight_summary)
    _write_json(
        preflight / "evidence_packages.json",
        [{"task_id": "task-fixture", "relevance": {"status": "adequate"}}],
    )
    _write_json(preflight / "audit.json", {"blocking_checks_passed": True})
    _write_json(preflight / "manifest.json", {"artifact_sha256": {}})
    reviews = root / "artifacts" / "draft-reviews" / "review-20260101T020000000000Z-fixture"
    review_summary = {
        "review_id": reviews.name,
        "status": "complete",
        "policy": "explicit_human_draft_quality_measurement_only",
        "reviews_total": 1,
        "useful_reviews": 0,
        "needs_revision_reviews": 1,
        "rejected_reviews": 0,
        "total_minutes_saved": 4,
        "source_drafts_accepted": 0,
        "work_tasks_completed": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(reviews / "summary.json", review_summary)
    _write_json(
        reviews / "review.json",
        {
            "review_id": reviews.name,
            "draft_run_id": drafts.name,
            "task_id": "task-fixture",
            "verdict": "needs_revision",
            "citation_check": "pass",
            "relevance_check": "fail",
            "factual_check": "not_checked",
            "minutes_saved": 4,
            "human_confirmed": True,
            "source_draft_accepted": False,
            "work_task_completed": False,
        },
    )
    _write_json(
        reviews / "metrics.json",
        {
            "reviews_total": 1,
            "useful_reviews": 0,
            "needs_revision_reviews": 1,
            "rejected_reviews": 0,
            "useful_rate": 0.0,
            "total_minutes_saved": 4,
            "mean_minutes_saved": 4.0,
            "sample_status": "insufficient_sample",
            "quality_claim": None,
        },
    )
    _write_json(reviews / "audit.json", {"blocking_checks_passed": True})
    _write_json(reviews / "manifest.json", {"artifact_sha256": {}})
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
    assert status["research_drafts"]["accepted_drafts"] == 0
    assert status["draft_review"]["source_drafts_accepted"] == 0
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
    assert evidence["data"][0]["deflated_sharpe_probability"] is None
    assert evidence["data"][0]["sealed_cohort_deflated_sharpe_probability"] == 0.91
    assert forward["data"][0]["sessions_required"] == 21


def test_equal_weight_reference_uses_common_window_without_changing_artifacts(tmp_path):
    root = _runtime_fixture(tmp_path)
    directory = root / "artifacts" / "quant" / RUN_ID
    summary = json.loads((directory / "summary.json").read_text())
    summary["tournament"] = {
        "common_evaluation_window": {"start_date": "2025-12-30", "end_date": "2025-12-31"}
    }
    _write_json(directory / "summary.json", summary)
    baseline = directory / "baseline_equal_weight_monthly.csv"
    baseline.write_text(
        "date,net_return,transaction_cost,turnover\n2025-12-29,.9,0,0\n2025-12-30,.01,.001,.2\n2025-12-31,-.01,0,0\n"
    )
    before = baseline.read_bytes()
    view = AtlasReadModel(root).quant_table(RUN_ID, "strategy-comparison")
    row = view["data"][-1]
    assert row["strategy_id"] == "equal_weight_monthly"
    assert row["role"] == "reference"
    assert row["common_window_observations"] == 2
    assert row["common_window_cagr"] < 0
    assert baseline.read_bytes() == before


def test_world_projection_is_bounded_traceable_and_research_only(tmp_path: Path) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    registry = model.world_runs()
    latest = model.latest_world()
    risk = model.world_table(WORLD_RUN_ID, "risk-summary", limit=1)
    agents = model.latest_world_agents()

    assert registry["count"] == 1
    assert registry["runs"][0]["run_id"] == WORLD_RUN_ID
    assert latest["summary"]["blocking_checks_passed"] is True
    assert latest["audit"]["blocking_checks_passed"] is True
    assert latest["risk_summary"][0]["entity_name"] == "Fixture Company"
    assert latest["events"][0]["source_url"] == "https://example.test/event"
    assert latest["trade_flows"][0]["commodity_code"] == 8542
    assert latest["world_agents"]["summary"]["model_successes"] == 4
    assert latest["recommendation"] is None
    assert latest["investment_ready"] is False
    assert latest["live_trading"] is False
    assert risk["meta"]["total"] == 1
    assert agents["proposals"][0]["human_review_required"] is True
    assert agents["accepted_proposals"] == 0
    assert agents["work_completed"] == 0

    with pytest.raises(FrontendDataNotFound, match="invalid world run"):
        model.world_run("../world-invalid")
    with pytest.raises(FrontendDataNotFound, match="unknown world table"):
        model.world_table(WORLD_RUN_ID, "orders")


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


def test_phase4_projection_exposes_maturity_controls_and_promotion_barriers(
    tmp_path: Path,
) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    latest = model.latest_phase4()
    history = model.phase4_runs()

    assert latest["paper_sessions"]["prospective_eligible_sessions"] == 0
    assert latest["session_continuity"]["blocking_checks_passed"] is True
    assert latest["reconciliation"]["blocking_checks_passed"] is True
    assert latest["controls"]["paper_operation_permitted"] is True
    assert latest["operator_identity"]["roles_ready_for_pilot_review"] is False
    assert latest["promotion"]["status"] == "collecting_evidence"
    assert latest["requirements"][0]["required"] == 3
    assert latest["breaches"] == []
    assert latest["automatic_promotion"] is False
    assert latest["pilot_authorized"] is False
    assert latest["orders_sent"] == 0
    assert history["count"] == 1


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


def test_local_draft_projection_requires_review_and_completes_no_work_task(
    tmp_path: Path,
) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    latest = model.latest_drafts()
    history = model.draft_runs()

    assert latest["summary"]["drafts_created"] == 1
    assert latest["drafts"][0]["review_status"] == "pending_human_review"
    assert latest["drafts"][0]["accepted"] is False
    assert latest["accepted_drafts"] == 0
    assert latest["work_tasks_completed"] == 0
    assert latest["external_network_requests"] == 0
    assert latest["orders_sent"] == 0
    assert history["count"] == 1


def test_draft_preflight_projection_is_model_free_and_exposes_relevance(
    tmp_path: Path,
) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    latest = model.latest_draft_preflight()
    history = model.draft_preflight_runs()

    assert latest["summary"]["tasks_ready"] == 1
    assert latest["evidence_packages"][0]["relevance"]["status"] == "adequate"
    assert latest["model_requests"] == 0
    assert latest["external_network_requests"] == 0
    assert latest["orders_sent"] == 0
    assert history["count"] == 1


def test_draft_review_projection_measures_feedback_without_mutating_source(
    tmp_path: Path,
) -> None:
    model = AtlasReadModel(_runtime_fixture(tmp_path))

    latest = model.latest_draft_reviews()
    history = model.draft_review_runs()

    assert latest["metrics"]["reviews_total"] == 1
    assert latest["latest_review"]["verdict"] == "needs_revision"
    assert latest["source_drafts_accepted"] == 0
    assert latest["work_tasks_completed"] == 0
    assert latest["orders_sent"] == 0
    assert history["count"] == 1


def test_empty_draft_review_projection_is_live_and_makes_no_quality_claim(
    tmp_path: Path,
) -> None:
    model = AtlasReadModel(tmp_path)

    latest = model.latest_draft_reviews()

    assert latest["status"] == "awaiting_human_review"
    assert latest["metrics"]["reviews_total"] == 0
    assert latest["metrics"]["quality_claim"] is None


def test_router_returns_stable_errors_and_contract(tmp_path: Path) -> None:
    router = AtlasApiRouter(AtlasReadModel(_runtime_fixture(tmp_path)))

    contract = router.dispatch("/api")
    missing = router.dispatch("/api/companies/UNKNOWN")
    invalid_limit = router.dispatch("/api/quant/runs", {"limit": ["many"]})

    assert contract.status == HTTPStatus.OK
    assert contract.payload["read_only"] is True
    assert "GET /api/work/latest" in contract.payload["endpoints"]
    assert "GET /api/drafts/latest" in contract.payload["endpoints"]
    assert "GET /api/draft-preflight/latest" in contract.payload["endpoints"]
    assert "GET /api/draft-reviews/latest" in contract.payload["endpoints"]
    assert "GET /api/world/latest" in contract.payload["endpoints"]
    assert "GET /api/world-agents/latest" in contract.payload["endpoints"]
    assert "risk-summary" in contract.payload["world_tables"]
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
        assert post_error.value.code == HTTPStatus.FORBIDDEN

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
