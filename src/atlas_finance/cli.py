from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import date
from pathlib import Path

import duckdb
import polars as pl

from atlas_finance import __version__
from atlas_finance.audit import run_stage2_audit
from atlas_finance.company import build_company_dossier
from atlas_finance.company_research import ResearchError, build_research
from atlas_finance.connectors.alpha_vantage import AlphaVantageClient
from atlas_finance.connectors.market_data import MarketDataClient, MarketDataError
from atlas_finance.connectors.sec import SecClient, SecError
from atlas_finance.connectors.tiingo import TiingoClient
from atlas_finance.connectors.world_common import WorldSourceError
from atlas_finance.control_plane import ControlPlaneError, record_kill_switch_action
from atlas_finance.daily import DailyRunError, run_daily
from atlas_finance.decision_journal import DecisionJournalError, update_decision_journal
from atlas_finance.draft_review import DraftReviewError, record_draft_review
from atlas_finance.financials import (
    FinancialNormalizationError,
    build_financial_normalization,
)
from atlas_finance.local_api import (
    DEFAULT_CORS_ORIGINS,
    LocalApiError,
    serve_local_api,
)
from atlas_finance.market import build_market_history
from atlas_finance.operator_identity import (
    OperatorIdentityError,
    approve_role_enrollment,
    bootstrap_owner,
    operator_identity_status,
    request_role_enrollment,
)
from atlas_finance.phase4_pipeline import Phase4CycleError, run_phase4_cycle
from atlas_finance.pipeline import run_demo
from atlas_finance.promotion_gate import PromotionGateError, record_pilot_approval
from atlas_finance.quant.lifecycle_pipeline import LifecycleRunError, run_lifecycle_ingestion
from atlas_finance.quant.pipeline import QuantRunError, run_quant_baseline
from atlas_finance.research_drafts import (
    ResearchDraftError,
    preflight_research_drafts,
    update_research_drafts,
)
from atlas_finance.research_ops import ResearchOpsError, run_research_operations
from atlas_finance.research_work_queue import (
    ResearchWorkQueueError,
    update_research_work_queue,
)
from atlas_finance.runtime import frontend_dist, repository_root, resolve_runtime_root
from atlas_finance.shadow_portfolio import ShadowPortfolioError, update_shadow_portfolios
from atlas_finance.storage import Warehouse
from atlas_finance.terminal import build_terminal
from atlas_finance.thesis import ThesisError, add_thesis_hypothesis
from atlas_finance.valuation import ValuationError, load_valuation_scenarios
from atlas_finance.world.agents import WorldAgentError, run_world_agent_council
from atlas_finance.world.pipeline import WorldIntelligenceError, run_world_intelligence
from atlas_finance.world.temporal_graph import TemporalGraphError


def _doctor(runtime_root: Path) -> int:
    runtime_root.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(runtime_root)
    result = {
        "status": "ready",
        "atlas_version": __version__,
        "python": sys.version.split()[0],
        "duckdb": duckdb.__version__,
        "polars": pl.__version__,
        "runtime_root": str(runtime_root),
        "free_disk_gb": round(usage.free / 1024**3, 2),
        "sec_user_agent_configured": bool(os.environ.get("SEC_USER_AGENT")),
        "tiingo_api_key_configured": bool(os.environ.get("TIINGO_API_KEY")),
        "alpha_vantage_api_key_configured": bool(os.environ.get("ALPHA_VANTAGE_API_KEY")),
        "live_trading": False,
    }
    print(json.dumps(result, indent=2))
    return 0


def _demo(runtime_root: Path) -> int:
    outcome = run_demo(runtime_root)
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "report": str(outcome.report_path),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _status(runtime_root: Path) -> int:
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    if not warehouse_path.exists():
        print(
            json.dumps(
                {
                    "status": "empty",
                    "message": "run atlas demo, atlas company TICKER or atlas prices TICKER first",
                },
                indent=2,
            )
        )
        return 0
    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    print(
        json.dumps(
            {
                "status": "ready",
                "warehouse": str(warehouse_path),
                "research_runs": warehouse.latest_runs(),
                "company_dossiers": warehouse.latest_company_dossiers(),
                "market_updates": warehouse.latest_market_updates(),
                "financial_normalizations": warehouse.latest_financial_normalizations(),
                "company_research": warehouse.latest_company_research(),
            },
            indent=2,
        )
    )
    return 0


def _company(args: argparse.Namespace, runtime_root: Path) -> int:
    client = SecClient(
        runtime_root,
        user_agent=os.environ.get("SEC_USER_AGENT"),
    )
    try:
        outcome = build_company_dossier(
            runtime_root,
            ticker=args.ticker,
            client=client,
            refresh=args.refresh,
            offline=args.offline,
        )
    except SecError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "ticker": outcome.ticker,
                "report": str(outcome.report_path),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _prices(args: argparse.Namespace, runtime_root: Path) -> int:
    client = _market_client(runtime_root, args.provider, adjusted=args.adjusted)
    try:
        outcome = build_market_history(
            runtime_root,
            symbol=args.ticker,
            client=client,
            refresh=args.refresh,
            offline=args.offline,
        )
    except MarketDataError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "symbol": outcome.symbol,
                "artifacts": str(outcome.artifact_dir),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _financials(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = build_financial_normalization(
            runtime_root,
            ticker=args.ticker,
            as_of=args.as_of,
        )
    except FinancialNormalizationError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "ticker": outcome.ticker,
                "artifacts": str(outcome.artifact_dir),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _research(args: argparse.Namespace, runtime_root: Path) -> int:
    client = SecClient(
        runtime_root,
        user_agent=os.environ.get("SEC_USER_AGENT"),
    )
    try:
        scenarios = load_valuation_scenarios(args.valuation_scenarios)
        outcome = build_research(
            runtime_root,
            ticker=args.ticker,
            as_of=args.as_of,
            client=client,
            refresh_documents=args.refresh_documents,
            offline=args.offline,
            valuation_scenarios=scenarios,
        )
    except (ResearchError, ValuationError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "ticker": outcome.ticker,
                "report": str(outcome.report_path),
                "artifacts": str(outcome.artifact_dir),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _daily(args: argparse.Namespace, runtime_root: Path) -> int:
    sec_client = SecClient(
        runtime_root,
        user_agent=os.environ.get("SEC_USER_AGENT"),
    )
    market_client = _configured_market_client(
        runtime_root,
        args.market_provider,
        adjusted=args.adjusted_market,
    )
    try:
        scenarios = load_valuation_scenarios(args.valuation_scenarios)
        outcome = run_daily(
            runtime_root,
            watchlist_path=args.watchlist,
            as_of=args.as_of,
            sec_client=sec_client,
            market_client=market_client,
            offline=args.offline,
            ollama_model=args.ollama_model,
            valuation_scenarios=scenarios,
            ollama_policy="all" if args.ollama_all else "changes",
            progress=lambda line: print(line, file=sys.stderr, flush=True),
        )
    except (DailyRunError, ValuationError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    market_errors = outcome.summary.get("market_errors")
    print(
        json.dumps(
            {
                "status": "market_errors" if market_errors else "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    # A run that refreshed no price for some ticker must not look like a clean night.
    return 3 if market_errors else 0


def _terminal(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = build_terminal(runtime_root, watchlist_path=args.watchlist)
    except DailyRunError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "terminal": str(outcome.path),
                "summary": str(outcome.summary_path),
                "coverage": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _audit(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = run_stage2_audit(runtime_root, watchlist_path=args.watchlist)
    except DailyRunError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "audit_status": outcome.summary["status"],
                "report": str(outcome.report_path),
                "artifacts": str(outcome.artifact_dir),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _quant_run(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = run_quant_baseline(
            runtime_root,
            watchlist_path=args.watchlist,
            config_path=args.config,
            as_of=args.as_of,
            strategies_path=args.strategies,
            universe_path=args.universe,
            capacity_path=args.capacity,
            optimization_path=args.optimization,
            execution_impact_path=args.execution_impact,
            exit_returns_path=args.exit_returns,
            evidence_path=args.evidence,
            forward_validation_path=args.forward_validation,
        )
    except QuantRunError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "report": str(outcome.report_path),
                "artifacts": str(outcome.artifact_dir),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _lifecycle_run(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = run_lifecycle_ingestion(
            runtime_root,
            config_path=args.config,
            tiingo_api_key=os.environ.get("TIINGO_API_KEY"),
            optimization_template_path=args.optimization_template,
            refresh_directory=args.refresh_directory,
            refresh_verifications=args.refresh_verifications,
            refresh_prices=args.refresh_prices,
            offline=args.offline,
        )
    except LifecycleRunError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "universe": str(outcome.universe_path),
                "exit_returns": str(outcome.exit_returns_path),
                "optimization": str(outcome.optimization_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _world_run(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = run_world_intelligence(
            runtime_root,
            config_path=args.config,
            offline=args.offline,
        )
    except (WorldIntelligenceError, WorldSourceError, TemporalGraphError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "report": str(outcome.artifact_dir / "report.html"),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _world_agents(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = run_world_agent_council(
            runtime_root,
            world_run_id=args.world_run,
            model=args.model,
            endpoint=args.endpoint,
            use_ollama=not args.deterministic_only,
        )
    except WorldAgentError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "idempotent_replay": outcome.idempotent_replay,
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _research_operations(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = run_research_operations(
            runtime_root,
            as_of=args.as_of,
            operations_config_path=args.operations_config,
            watchlist_path=args.watchlist,
            quant_config_path=args.config,
            strategies_path=args.strategies,
            universe_path=args.universe,
            capacity_path=args.capacity,
            evidence_path=args.evidence,
            forward_validation_path=args.forward_validation,
            shadow_portfolio_path=args.shadow_portfolio,
            decision_journal_path=args.decision_journal,
            work_queue_path=args.work_queue,
            research_drafts_path=args.research_drafts,
        )
    except ResearchOpsError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success" if outcome.summary["status"] != "blocked" else "blocked",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "idempotent_replay": outcome.idempotent_replay,
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 2 if outcome.summary["status"] == "blocked" else 0


def _shadow_portfolio(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = update_shadow_portfolios(
            runtime_root,
            as_of=args.as_of,
            config_path=args.config,
        )
    except ShadowPortfolioError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "summary": outcome.payload,
            },
            indent=2,
        )
    )
    return 0


def _phase4_run(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = run_phase4_cycle(
            runtime_root,
            as_of=args.as_of,
            shadow_config_path=args.shadow_config,
            paper_session_config_path=args.paper_session_config,
            continuity_config_path=args.continuity_config,
            reconciliation_config_path=args.reconciliation_config,
            control_config_path=args.control_config,
            promotion_config_path=args.promotion_config,
            quant_run_id=args.quant_run,
        )
    except Phase4CycleError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _paper_kill_switch(args: argparse.Namespace, runtime_root: Path) -> int:
    action = "engage_paper_kill_switch" if args.state == "engage" else "release_paper_kill_switch"
    try:
        event = record_kill_switch_action(
            runtime_root,
            action=action,
            actor_id=args.actor,
            actor_role=args.role,
            reason=args.reason,
            confirmation=args.confirmation,
        )
    except ControlPlaneError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps({"status": "success", "event": event}, indent=2))
    return 0


def _pilot_review(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        event = record_pilot_approval(
            runtime_root,
            evidence_fingerprint=args.evidence_fingerprint,
            actor_id=args.actor,
            actor_role=args.role,
            decision=args.decision,
            reason=args.reason,
            confirmation=args.confirmation,
        )
    except PromotionGateError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps({"status": "success", "event": event}, indent=2))
    return 0


def _operator_bootstrap(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        event = bootstrap_owner(
            runtime_root,
            actor_id=args.actor,
            confirmation=args.confirmation,
        )
    except OperatorIdentityError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps({"status": "success", "event": event}, indent=2))
    return 0


def _operator_request(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        event = request_role_enrollment(
            runtime_root,
            actor_id=args.actor,
            actor_role=args.role,
            reason=args.reason,
        )
    except OperatorIdentityError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps({"status": "success", "event": event}, indent=2))
    return 0


def _operator_approve(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        event = approve_role_enrollment(
            runtime_root,
            request_id=args.request_id,
            sponsor_actor_id=args.sponsor,
            confirmation=args.confirmation,
        )
    except OperatorIdentityError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps({"status": "success", "event": event}, indent=2))
    return 0


def _operator_status(runtime_root: Path) -> int:
    try:
        status = operator_identity_status(runtime_root)
    except OperatorIdentityError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps(status, indent=2))
    return 0


def _forward_quarantine(args: argparse.Namespace, runtime_root: Path) -> int:
    from atlas_finance.forward_quarantine import (
        ForwardQuarantineError,
        quarantine_candidates,
        quarantine_invalid_forecasts,
    )

    try:
        if args.confirmation is None:
            # Preview only: nothing is written without the exact confirmation phrase.
            candidates = quarantine_candidates(runtime_root, shadow_config_path=args.shadow_config)
            print(
                json.dumps(
                    {"status": "preview", "written": False, "candidates": candidates}, indent=2
                )
            )
            return 0
        result = quarantine_invalid_forecasts(
            runtime_root,
            shadow_config_path=args.shadow_config,
            actor_id=args.actor,
            reason=args.reason,
            confirmation=args.confirmation,
        )
    except ForwardQuarantineError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps(result, indent=2))
    return 0


def _paper_retire(args: argparse.Namespace, runtime_root: Path) -> int:
    from atlas_finance.paper_lifecycle import PaperLifecycleError, retire_paper_accounts

    try:
        result = retire_paper_accounts(
            runtime_root,
            forecast_ids=args.forecast_id,
            shadow_config_path=args.shadow_config,
            actor_id=args.actor,
            reason=args.reason,
            confirmation=args.confirmation,
            as_of=args.as_of,
        )
    except PaperLifecycleError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps(result, indent=2))
    return 0


def _phase4_status(args: argparse.Namespace, runtime_root: Path) -> int:
    from atlas_finance.phase4_diagnostics import inspect_phase4

    result = inspect_phase4(runtime_root, as_of=args.as_of)
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    return 2 if result["status"] == "blocked" else 0


def _decision_journal(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = update_decision_journal(
            runtime_root,
            as_of=args.as_of,
            config_path=args.config,
        )
    except DecisionJournalError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "idempotent_replay": outcome.idempotent_replay,
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _research_work_queue(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = update_research_work_queue(
            runtime_root,
            as_of=args.as_of,
            config_path=args.config,
        )
    except ResearchWorkQueueError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "idempotent_replay": outcome.idempotent_replay,
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _research_drafts(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = update_research_drafts(
            runtime_root,
            as_of=args.as_of,
            config_path=args.config,
            work_run_id=args.work_run,
        )
    except ResearchDraftError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "idempotent_replay": outcome.idempotent_replay,
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _research_draft_preflight(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = preflight_research_drafts(
            runtime_root,
            as_of=args.as_of,
            config_path=args.config,
            work_run_id=args.work_run,
        )
    except ResearchDraftError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "idempotent_replay": outcome.idempotent_replay,
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _draft_review(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = record_draft_review(
            runtime_root,
            draft_run_id=args.draft_run,
            task_id=args.task_id,
            verdict=args.verdict,
            citation_check=args.citation_check,
            relevance_check=args.relevance_check,
            factual_check=args.factual_check,
            minutes_saved=args.minutes_saved,
            reviewer_label=args.reviewer,
            note=args.note,
            human_confirmed=args.confirm_human_review,
        )
    except DraftReviewError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "review_id": outcome.review_id,
                "artifacts": str(outcome.artifact_dir),
                "idempotent_replay": outcome.idempotent_replay,
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _serve(args: argparse.Namespace, runtime_root: Path) -> int:
    origins = tuple(args.cors_origin) if args.cors_origin else DEFAULT_CORS_ORIGINS
    try:
        serve_local_api(
            runtime_root,
            host=args.host,
            port=args.port,
            allowed_origins=origins,
            static_root=frontend_dist() if args.terminal else None,
            source_root=repository_root() if args.actions else None,
            library_actions=args.library_actions,
        )
    except KeyboardInterrupt:
        return 0
    except (LocalApiError, OSError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    return 0


def _lab_run(args: argparse.Namespace, runtime_root: Path) -> int:
    from atlas_finance.lab import factory, findings, ledger
    from atlas_finance.lab.data import LabDataError

    if args.loop:
        return factory.run_loop(
            runtime_root, args.config, args.watchlist, parent_pid=args.parent_pid
        )
    try:
        config = factory.load_config(args.config)
        summary = factory.run_batch(
            runtime_root, config, args.watchlist, maximum_trials=args.max_trials
        )
        counts = findings.build_findings(runtime_root, config.bar)["counts"]
    except (factory.LabError, LabDataError, ledger.LabLedgerError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                **summary,
                "counts": counts,
                "recommendation": None,
                "live_trading": False,
            },
            indent=2,
        )
    )
    return 0


def _reference_run(runtime_root: Path) -> int:
    from atlas_finance.market_calendar import MarketCalendarError
    from atlas_finance.quant.forward_validation import ForwardValidationError
    from atlas_finance.reference import ReferenceError, run

    try:
        payload = run(runtime_root)
    except (
        ReferenceError,
        ForwardValidationError,
        MarketCalendarError,
        OSError,
        ValueError,
        KeyError,
        duckdb.Error,
    ) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if payload.get("capture_errors") else 0


def _market_client(
    runtime_root: Path, provider: str, *, adjusted: bool = False
) -> MarketDataClient:
    if provider == "tiingo":
        return TiingoClient(runtime_root, api_key=os.environ.get("TIINGO_API_KEY"))
    if provider == "alpha-vantage":
        return AlphaVantageClient(
            runtime_root,
            api_key=os.environ.get("ALPHA_VANTAGE_API_KEY"),
            adjusted=adjusted,
        )
    raise ValueError(f"unsupported market provider: {provider}")


def _configured_market_client(
    runtime_root: Path, provider: str, *, adjusted: bool = False
) -> MarketDataClient | None:
    required_key = "TIINGO_API_KEY" if provider == "tiingo" else "ALPHA_VANTAGE_API_KEY"
    if not os.environ.get(required_key):
        return None
    return _market_client(runtime_root, provider, adjusted=adjusted)


def _thesis_add(args: argparse.Namespace, runtime_root: Path) -> int:
    try:
        outcome = add_thesis_hypothesis(
            runtime_root,
            ticker=args.ticker,
            statement=args.statement,
            metric_id=args.metric,
            operator=args.operator,
            threshold=args.threshold,
            deadline=args.deadline,
            as_of=args.as_of,
            confidence_probability=args.confidence,
        )
    except ThesisError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "ticker": outcome.ticker,
                "thesis_id": outcome.thesis_id,
                "version": outcome.version,
                "hypothesis_id": outcome.hypothesis_id,
                "artifacts": str(outcome.artifact_dir),
                "warehouse": str(outcome.warehouse_path),
                "live_trading": False,
            },
            indent=2,
        )
    )
    return 0


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected an ISO date such as 2025-12-31") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="atlas", description="Atlas local research core")
    parser.add_argument(
        "--runtime",
        default=None,
        help="runtime data directory; defaults to ATLAS_HOME or .atlas-runtime",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    income_update = subparsers.add_parser(
        "fixed-income-update", help="cargar fuentes TES públicas permitidas con procedencia"
    )
    income_mode = income_update.add_mutually_exclusive_group()
    income_mode.add_argument("--offline", action="store_true", help="reproducir originales sin red")
    income_mode.add_argument(
        "--manifest", type=Path, help="importar exportaciones oficiales locales"
    )
    income_status = subparsers.add_parser(
        "fixed-income-status", help="consultar cobertura, calidad y fuentes TES sin escrituras"
    )
    income_status.add_argument("--as-of", type=date.fromisoformat, help="corte de observación ISO")
    from atlas_finance.fixed_income import cli as tes_cli

    tes_cli.register(subparsers)
    subparsers.add_parser("doctor", help="check the local runtime")
    subparsers.add_parser("demo", help="run the audited offline demonstration")
    subparsers.add_parser(
        "status", help="show recent research, company dossiers and market updates"
    )
    company_parser = subparsers.add_parser(
        "company", help="build a source-traceable SEC company dossier"
    )
    company_parser.add_argument("ticker", help="US-listed ticker, for example AAPL")
    company_mode = company_parser.add_mutually_exclusive_group()
    company_mode.add_argument(
        "--refresh", action="store_true", help="ignore fresh cache and fetch new SEC snapshots"
    )
    company_mode.add_argument(
        "--offline", action="store_true", help="use cached SEC snapshots without network access"
    )
    prices_parser = subparsers.add_parser(
        "prices", help="download and validate source-traceable daily market prices"
    )
    prices_parser.add_argument("ticker", help="US-listed ticker, for example AAPL")
    prices_parser.add_argument(
        "--provider",
        choices=("tiingo", "alpha-vantage"),
        default="tiingo",
        help="market source; Tiingo is the free default",
    )
    prices_parser.add_argument(
        "--adjusted",
        action="store_true",
        help="request adjusted Alpha Vantage data; Tiingo EOD already includes adjustments",
    )
    prices_mode = prices_parser.add_mutually_exclusive_group()
    prices_mode.add_argument(
        "--refresh", action="store_true", help="ignore fresh cache and fetch market prices"
    )
    prices_mode.add_argument(
        "--offline", action="store_true", help="use cached market prices without network access"
    )
    financials_parser = subparsers.add_parser(
        "financials", help="normalize the stored SEC facts into auditable financial history"
    )
    financials_parser.add_argument("ticker", help="stored US-listed ticker, for example AAPL")
    financials_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="use only facts filed on or before this ISO date; defaults to today",
    )
    research_parser = subparsers.add_parser(
        "research", help="build a unified source-traceable company research package"
    )
    research_parser.add_argument("ticker", help="stored US-listed ticker, for example AAPL")
    research_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="use only information available on or before this ISO date",
    )
    research_mode = research_parser.add_mutually_exclusive_group()
    research_mode.add_argument(
        "--refresh-documents",
        action="store_true",
        help="ignore fresh filing-document cache and download again",
    )
    research_mode.add_argument(
        "--offline",
        action="store_true",
        help="use only verified filing-document cache and stored data",
    )
    research_parser.add_argument(
        "--valuation-scenarios",
        type=Path,
        default=Path("config/valuation_scenarios.json"),
        help="explicit deterministic scenario assumptions",
    )
    daily_parser = subparsers.add_parser(
        "daily", help="update or audit a watchlist and propose the next research tasks"
    )
    daily_parser.add_argument(
        "--watchlist",
        type=Path,
        default=Path("config/watchlist.json"),
        help="JSON watchlist; defaults to the Stage 2 pilot",
    )
    daily_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="research cutoff date; defaults to today",
    )
    daily_parser.add_argument(
        "--offline",
        action="store_true",
        help="use only stored dossiers, prices and verified document caches",
    )
    daily_parser.add_argument(
        "--ollama-model",
        default=None,
        help="optional local model for cited draft briefs, for example qwen3:4b",
    )
    daily_parser.add_argument(
        "--ollama-all",
        action="store_true",
        help="draft every ticker even without a new filing or material deviation",
    )
    daily_parser.add_argument(
        "--valuation-scenarios",
        type=Path,
        default=Path("config/valuation_scenarios.json"),
        help="explicit deterministic scenario assumptions",
    )
    daily_parser.add_argument(
        "--market-provider",
        choices=("tiingo", "alpha-vantage"),
        default="tiingo",
        help="market source; Tiingo is the free default",
    )
    daily_parser.add_argument(
        "--adjusted-market",
        action="store_true",
        help="request adjusted Alpha Vantage data; ignored by Tiingo",
    )
    terminal_parser = subparsers.add_parser(
        "terminal", help="build the read-only local analyst terminal"
    )
    terminal_parser.add_argument(
        "--watchlist",
        type=Path,
        default=Path("config/watchlist.json"),
        help="JSON watchlist; defaults to the Stage 2 pilot",
    )
    audit_parser = subparsers.add_parser(
        "audit", help="audit Stage 2 lineage, temporal integrity and pilot coverage"
    )
    audit_parser.add_argument(
        "--watchlist",
        type=Path,
        default=Path("config/watchlist.json"),
        help="JSON watchlist; defaults to the Stage 2 pilot",
    )
    quant_parser = subparsers.add_parser(
        "quant-run", help="run the research-only quantitative evidence pipeline"
    )
    quant_parser.add_argument(
        "--watchlist",
        type=Path,
        default=Path("config/watchlist.json"),
        help="JSON watchlist backed by stored adjusted market history",
    )
    quant_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/quant_baseline.json"),
        help="versioned quantitative assumptions",
    )
    quant_parser.add_argument(
        "--strategies",
        type=Path,
        default=Path("config/quant_strategies.json"),
        help="versioned candidate strategy registry",
    )
    quant_parser.add_argument(
        "--universe",
        type=Path,
        default=Path("config/quant_universe.json"),
        help="versioned temporal universe membership contract",
    )
    quant_parser.add_argument(
        "--capacity",
        type=Path,
        default=Path("config/quant_capacity.json"),
        help="versioned liquidity, AUM-scenario and friction assumptions",
    )
    quant_parser.add_argument(
        "--optimization",
        type=Path,
        default=Path("config/quant_optimization.json"),
        help="versioned walk-forward optimization and portfolio constraints",
    )
    quant_parser.add_argument(
        "--execution-impact",
        type=Path,
        default=Path("config/quant_execution_impact.json"),
        help="versioned spread, impact and intraday scenario assumptions",
    )
    quant_parser.add_argument(
        "--exit-returns",
        type=Path,
        default=None,
        help="verified terminal-return artifact required by survivorship-controlled universes",
    )
    quant_parser.add_argument(
        "--evidence",
        type=Path,
        default=Path("config/quant_evidence.json"),
        help="versioned OOS and multiple-testing evidence contract",
    )
    quant_parser.add_argument(
        "--forward-validation",
        type=Path,
        default=Path("config/quant_forward_validation.json"),
        help="versioned prospective ledger and horizon-evaluation contract",
    )
    quant_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="hard market-data cutoff for the experiment",
    )
    lifecycle_parser = subparsers.add_parser(
        "lifecycle-run",
        help="materialize a deterministic historical cohort with verified exits",
    )
    lifecycle_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/historical_universe_pilot.json"),
    )
    lifecycle_parser.add_argument(
        "--optimization-template",
        type=Path,
        default=Path("config/quant_optimization.json"),
    )
    lifecycle_parser.add_argument("--offline", action="store_true")
    lifecycle_parser.add_argument("--refresh-directory", action="store_true")
    lifecycle_parser.add_argument("--refresh-verifications", action="store_true")
    lifecycle_parser.add_argument("--refresh-prices", action="store_true")
    world_parser = subparsers.add_parser(
        "world-run",
        help="build an audited temporal graph of global events and exposures",
    )
    world_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/world_intelligence.json"),
        help="countries, companies, free sources and exposure policy",
    )
    world_parser.add_argument(
        "--offline",
        action="store_true",
        help="rebuild only from immutable verified source cache",
    )
    world_agents_parser = subparsers.add_parser(
        "world-agents",
        help="create cited specialized proposals from a sealed world run",
    )
    world_agents_parser.add_argument(
        "--world-run",
        default=None,
        help="sealed world run id; defaults to latest complete run",
    )
    world_agents_parser.add_argument("--model", default="qwen3:4b")
    world_agents_parser.add_argument(
        "--endpoint",
        default="http://127.0.0.1:11434",
        help="loopback-only Ollama endpoint",
    )
    world_agents_parser.add_argument(
        "--deterministic-only",
        action="store_true",
        help="create specialized proposals without calling Ollama",
    )
    operations_parser = subparsers.add_parser(
        "research-ops",
        help="run one idempotent research-only operational cycle",
    )
    operations_parser.add_argument(
        "--operations-config",
        type=Path,
        default=Path("config/research_operations.json"),
        help="versioned operational health and guardrail contract",
    )
    operations_parser.add_argument(
        "--watchlist",
        type=Path,
        default=Path("config/watchlist.json"),
    )
    operations_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/quant_baseline.json"),
    )
    operations_parser.add_argument(
        "--strategies",
        type=Path,
        default=Path("config/quant_strategies.json"),
    )
    operations_parser.add_argument(
        "--universe",
        type=Path,
        default=Path("config/quant_universe.json"),
    )
    operations_parser.add_argument(
        "--capacity",
        type=Path,
        default=Path("config/quant_capacity.json"),
    )
    operations_parser.add_argument(
        "--evidence",
        type=Path,
        default=Path("config/quant_evidence.json"),
    )
    operations_parser.add_argument(
        "--forward-validation",
        type=Path,
        default=Path("config/quant_forward_validation.json"),
    )
    operations_parser.add_argument(
        "--shadow-portfolio",
        type=Path,
        default=Path("config/shadow_portfolio.json"),
        help="paper-only notional, friction and exposure contract",
    )
    operations_parser.add_argument(
        "--decision-journal",
        type=Path,
        default=Path("config/decision_journal.json"),
        help="human hypothesis scorekeeping and calibration contract",
    )
    operations_parser.add_argument(
        "--work-queue",
        type=Path,
        default=Path("config/research_work_queue.json"),
        help="proposal-only task extraction and delegation contract",
    )
    operations_parser.add_argument(
        "--research-drafts",
        type=Path,
        default=Path("config/research_drafts.json"),
        help="loopback-only cited-draft contract with mandatory human review",
    )
    operations_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="hard operational cutoff; defaults to today",
    )
    shadow_parser = subparsers.add_parser(
        "shadow-portfolio",
        help="reconcile paper-only accounts from sealed forward forecasts",
    )
    shadow_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/shadow_portfolio.json"),
    )
    shadow_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="valuation cutoff; defaults to today",
    )
    phase4_parser = subparsers.add_parser(
        "phase4-run",
        help="run one controlled paper-evidence cycle with independent reconciliation",
    )
    phase4_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="hard operational cutoff; defaults to today",
    )
    phase4_parser.add_argument(
        "--shadow-config",
        type=Path,
        default=Path("config/shadow_portfolio.json"),
    )
    phase4_parser.add_argument(
        "--paper-session-config",
        type=Path,
        default=Path("config/paper_sessions.json"),
    )
    phase4_parser.add_argument(
        "--continuity-config",
        type=Path,
        default=Path("config/session_continuity.json"),
    )
    phase4_parser.add_argument(
        "--reconciliation-config",
        type=Path,
        default=Path("config/paper_reconciliation.json"),
    )
    phase4_parser.add_argument(
        "--control-config",
        type=Path,
        default=Path("config/controlled_operation.json"),
    )
    phase4_parser.add_argument(
        "--promotion-config",
        type=Path,
        default=Path("config/pilot_promotion.json"),
    )
    phase4_parser.add_argument(
        "--quant-run",
        default=None,
        help="optional sealed quantitative run; defaults to the latest",
    )
    kill_switch_parser = subparsers.add_parser(
        "paper-kill-switch",
        help="engage or explicitly release the paper-operation emergency stop",
    )
    kill_switch_parser.add_argument("state", choices=("engage", "release"))
    kill_switch_parser.add_argument("--actor", required=True, help="local actor label")
    kill_switch_parser.add_argument(
        "--role",
        required=True,
        choices=("researcher", "operations_officer", "risk_officer", "auditor"),
    )
    kill_switch_parser.add_argument("--reason", required=True)
    kill_switch_parser.add_argument(
        "--confirmation",
        default=None,
        help="exact confirmation phrase required only when releasing",
    )
    pilot_review_parser = subparsers.add_parser(
        "pilot-review",
        help="record a human pilot review without enabling execution",
    )
    pilot_review_parser.add_argument("--evidence-fingerprint", required=True)
    pilot_review_parser.add_argument("--actor", required=True, help="local actor label")
    pilot_review_parser.add_argument("--role", required=True, choices=("owner", "risk_officer"))
    pilot_review_parser.add_argument("--decision", required=True, choices=("approve", "reject"))
    pilot_review_parser.add_argument("--reason", required=True)
    pilot_review_parser.add_argument(
        "--confirmation",
        default=None,
        help="exact confirmation phrase required for approval",
    )
    operator_bootstrap_parser = subparsers.add_parser(
        "operator-bootstrap",
        help="bind the first owner role to the current operating-system identity",
    )
    operator_bootstrap_parser.add_argument("--actor", required=True)
    operator_bootstrap_parser.add_argument("--confirmation", required=True)
    operator_request_parser = subparsers.add_parser(
        "operator-request",
        help="request a sensitive role for the current operating-system identity",
    )
    operator_request_parser.add_argument("--actor", required=True)
    operator_request_parser.add_argument("--role", required=True, choices=("owner", "risk_officer"))
    operator_request_parser.add_argument("--reason", required=True)
    operator_approve_parser = subparsers.add_parser(
        "operator-approve",
        help="approve a pending role request as the OS-bound owner",
    )
    operator_approve_parser.add_argument("--request-id", required=True)
    operator_approve_parser.add_argument("--sponsor", required=True)
    operator_approve_parser.add_argument("--confirmation", required=True)
    subparsers.add_parser("operator-status", help="show sanitized OS-bound role enrollment status")
    decision_parser = subparsers.add_parser(
        "decision-journal",
        help="seal and score human-authored hypotheses without recommendations",
    )
    decision_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/decision_journal.json"),
    )
    decision_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="journal cutoff; defaults to today",
    )
    work_parser = subparsers.add_parser(
        "work-queue",
        help="build a deduplicated proposal-only queue from stored research gaps",
    )
    work_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/research_work_queue.json"),
    )
    work_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="queue cutoff; defaults to today",
    )
    drafts_parser = subparsers.add_parser(
        "research-drafts",
        help="create bounded local-model drafts from a sealed work queue",
    )
    drafts_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/research_drafts.json"),
    )
    drafts_parser.add_argument(
        "--work-run",
        default=None,
        help="optional sealed work queue run id; defaults to latest visible",
    )
    drafts_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="draft evidence cutoff; defaults to today",
    )
    preflight_parser = subparsers.add_parser(
        "research-draft-preflight",
        help="measure sealed evidence relevance without calling a language model",
    )
    preflight_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/research_drafts.json"),
    )
    preflight_parser.add_argument(
        "--work-run",
        default=None,
        help="optional sealed work queue run id; defaults to latest visible",
    )
    preflight_parser.add_argument(
        "--as-of",
        type=_iso_date,
        default=date.today(),
        help="evidence cutoff; defaults to today",
    )
    review_parser = subparsers.add_parser(
        "draft-review",
        help="record one explicit human quality review without completing the source task",
    )
    review_parser.add_argument("--draft-run", required=True, help="sealed local draft run id")
    review_parser.add_argument("--task-id", required=True, help="task id within the draft batch")
    review_parser.add_argument(
        "--verdict", required=True, choices=("useful", "needs_revision", "rejected")
    )
    for flag in ("citation", "relevance", "factual"):
        review_parser.add_argument(
            f"--{flag}-check",
            required=True,
            choices=("pass", "fail", "not_checked"),
        )
    review_parser.add_argument("--minutes-saved", required=True, type=int)
    review_parser.add_argument("--reviewer", required=True, help="short local reviewer label")
    review_parser.add_argument(
        "--note",
        default="",
        help="concise human note; required for needs_revision or rejected",
    )
    review_parser.add_argument(
        "--confirm-human-review",
        action="store_true",
        help="required acknowledgement that a person performed this review",
    )
    phase4_status_parser = subparsers.add_parser(
        "phase4-status", help="diagnose current Phase 4 state without writing data or artifacts"
    )
    phase4_status_parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    quarantine_parser = subparsers.add_parser(
        "forward-quarantine",
        help="owner-signed quarantine of sealed forecasts that violate paper limits",
    )
    quarantine_parser.add_argument("--actor", required=True, help="enrolled owner label")
    quarantine_parser.add_argument("--reason", required=True)
    quarantine_parser.add_argument(
        "--confirmation",
        default=None,
        help="exact confirmation phrase; omit it to preview without writing",
    )
    quarantine_parser.add_argument(
        "--shadow-config", type=Path, default=Path("config/shadow_portfolio.json")
    )
    retire_parser = subparsers.add_parser(
        "paper-retire",
        help="owner-signed retirement of paper accounts; history stays visible",
    )
    retire_parser.add_argument(
        "--forecast-id", action="append", required=True, help="repeat for each account"
    )
    retire_parser.add_argument("--actor", required=True, help="enrolled owner label")
    retire_parser.add_argument("--reason", required=True)
    retire_parser.add_argument("--confirmation", required=True)
    retire_parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    retire_parser.add_argument(
        "--shadow-config", type=Path, default=Path("config/shadow_portfolio.json")
    )
    serve_parser = subparsers.add_parser(
        "serve", help="start the loopback-only read API for the Atlas frontend"
    )
    serve_parser.add_argument(
        "--host",
        choices=("127.0.0.1", "localhost", "::1"),
        default="127.0.0.1",
        help="loopback interface; network exposure is intentionally unsupported",
    )
    serve_parser.add_argument("--port", type=int, default=8765)
    serve_parser.add_argument(
        "--library-actions", action="store_true", help="allow local PDF imports"
    )
    serve_parser.add_argument(
        "--terminal",
        action="store_true",
        help="also serve the built terminal from frontend/dist at the API root",
    )
    serve_parser.add_argument(
        "--actions",
        action="store_true",
        help="let the terminal launch the fixed job catalogue (data, quant, Phase 4)",
    )
    serve_parser.add_argument(
        "--cors-origin",
        action="append",
        default=None,
        help="allowed local frontend origin; repeat for more than one",
    )
    lab_parser = subparsers.add_parser(
        "lab-run", help="run pending research-lab experiments and record every attempt"
    )
    subparsers.add_parser(
        "reference-run", help="seal and capture the prospective equal-weight reference"
    )
    lab_parser.add_argument("--config", type=Path, default=Path("config/research_lab.json"))
    lab_parser.add_argument("--watchlist", type=Path, default=Path("config/watchlist.json"))
    lab_parser.add_argument("--max-trials", type=int, default=50)
    lab_parser.add_argument(
        "--loop",
        action="store_true",
        help="keep working until the stop file appears; sleeps when nothing is untried",
    )
    lab_parser.add_argument(
        "--parent-pid", type=int, default=None, help="exit when this process is gone"
    )
    thesis_parser = subparsers.add_parser(
        "thesis-add", help="add a human-authored measurable hypothesis to a versioned thesis"
    )
    thesis_parser.add_argument("ticker", help="stored US-listed ticker, for example AAPL")
    thesis_parser.add_argument("--statement", required=True, help="falsifiable hypothesis text")
    thesis_parser.add_argument(
        "--metric",
        required=True,
        help="calculated metric identifier, for example operating_margin",
    )
    thesis_parser.add_argument(
        "--operator", required=True, choices=(">", ">=", "<", "<="), help="comparison operator"
    )
    thesis_parser.add_argument("--threshold", required=True, type=float)
    thesis_parser.add_argument(
        "--confidence",
        type=float,
        default=None,
        help="human probability from 0.01 to 0.99; required for later calibration scoring",
    )
    thesis_parser.add_argument("--deadline", required=True, type=_iso_date)
    thesis_parser.add_argument("--as-of", type=_iso_date, default=date.today())
    import_parser = subparsers.add_parser("library-import", help="import a private academic PDF")
    import_parser.add_argument("--paper-id", required=True)
    import_parser.add_argument("--file", type=Path, required=True)
    import_parser.add_argument("--source", required=True)
    import_parser.add_argument("--rights-basis", required=True)
    subparsers.add_parser("library-status", help="inspect the private academic PDF library")
    focus_parser = subparsers.add_parser("focus-check", help="check the approved project freeze")
    focus_parser.add_argument("--command", dest="target_command")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    from atlas_finance import project_focus

    try:
        project_focus.ensure_command_allowed(args.command)
        if args.command == "focus-check":
            if args.target_command:
                project_focus.ensure_command_allowed(args.target_command)
            print(json.dumps(project_focus.load_focus().payload(), ensure_ascii=False, indent=2))
            raise SystemExit(0)
    except project_focus.FocusError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(2) from exc
    runtime_root = resolve_runtime_root(args.runtime)
    from atlas_finance.fixed_income import cli as tes_cli

    tes_code = tes_cli.dispatch(args, runtime_root)
    if tes_code is not None:
        raise SystemExit(tes_code)
    if args.command in {"fixed-income-update", "fixed-income-status"}:
        from atlas_finance.fixed_income import FixedIncomeError
        from atlas_finance.fixed_income.ingest import import_manifest, replay, update
        from atlas_finance.fixed_income.status import fixed_income_status

        try:
            if args.command == "fixed-income-status":
                result = fixed_income_status(runtime_root, args.as_of)
            elif args.offline:
                result = replay(runtime_root)
            elif args.manifest:
                result = import_manifest(runtime_root, args.manifest)
            else:
                result = update(runtime_root)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            raise SystemExit(2 if result["status"] == "partial" and result.get("errors") else 0)
        except (FixedIncomeError, OSError) as exc:
            print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
            raise SystemExit(2) from exc
    if args.command in {"library-import", "library-status"}:
        from atlas_finance.academic import AcademicError, load_catalog
        from atlas_finance.academic_library import MAX_PDF_BYTES, LibraryError, LibraryStore
        from atlas_finance.runtime import config_root

        try:
            library = LibraryStore(runtime_root)
            if args.command == "library-import":
                if args.file.stat().st_size > MAX_PDF_BYTES:
                    raise LibraryError("PDF mayor a 32 MiB")
                result = library.import_pdf(
                    args.paper_id,
                    args.file.read_bytes(),
                    source=args.source,
                    rights_basis=args.rights_basis,
                )
            else:
                result = {
                    p["paper_id"]: library.list_versions(p["paper_id"])
                    for p in load_catalog(config_root() / "academic_catalog.json")["papers"]
                }
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except (AcademicError, LibraryError, OSError) as exc:
            print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
            raise SystemExit(2) from exc
        raise SystemExit(0)
    if args.command == "company":
        raise SystemExit(_company(args, runtime_root))
    if args.command == "prices":
        raise SystemExit(_prices(args, runtime_root))
    if args.command == "financials":
        raise SystemExit(_financials(args, runtime_root))
    if args.command == "research":
        raise SystemExit(_research(args, runtime_root))
    if args.command == "daily":
        raise SystemExit(_daily(args, runtime_root))
    if args.command == "terminal":
        raise SystemExit(_terminal(args, runtime_root))
    if args.command == "audit":
        raise SystemExit(_audit(args, runtime_root))
    if args.command == "quant-run":
        raise SystemExit(_quant_run(args, runtime_root))
    if args.command == "lifecycle-run":
        raise SystemExit(_lifecycle_run(args, runtime_root))
    if args.command == "world-run":
        raise SystemExit(_world_run(args, runtime_root))
    if args.command == "world-agents":
        raise SystemExit(_world_agents(args, runtime_root))
    if args.command == "research-ops":
        raise SystemExit(_research_operations(args, runtime_root))
    if args.command == "shadow-portfolio":
        raise SystemExit(_shadow_portfolio(args, runtime_root))
    if args.command == "phase4-run":
        raise SystemExit(_phase4_run(args, runtime_root))
    if args.command == "paper-kill-switch":
        raise SystemExit(_paper_kill_switch(args, runtime_root))
    if args.command == "pilot-review":
        raise SystemExit(_pilot_review(args, runtime_root))
    if args.command == "operator-bootstrap":
        raise SystemExit(_operator_bootstrap(args, runtime_root))
    if args.command == "operator-request":
        raise SystemExit(_operator_request(args, runtime_root))
    if args.command == "operator-approve":
        raise SystemExit(_operator_approve(args, runtime_root))
    if args.command == "operator-status":
        raise SystemExit(_operator_status(runtime_root))
    if args.command == "phase4-status":
        raise SystemExit(_phase4_status(args, runtime_root))
    if args.command == "forward-quarantine":
        raise SystemExit(_forward_quarantine(args, runtime_root))
    if args.command == "paper-retire":
        raise SystemExit(_paper_retire(args, runtime_root))
    if args.command == "decision-journal":
        raise SystemExit(_decision_journal(args, runtime_root))
    if args.command == "work-queue":
        raise SystemExit(_research_work_queue(args, runtime_root))
    if args.command == "research-drafts":
        raise SystemExit(_research_drafts(args, runtime_root))
    if args.command == "research-draft-preflight":
        raise SystemExit(_research_draft_preflight(args, runtime_root))
    if args.command == "draft-review":
        raise SystemExit(_draft_review(args, runtime_root))
    if args.command == "serve":
        raise SystemExit(_serve(args, runtime_root))
    if args.command == "lab-run":
        raise SystemExit(_lab_run(args, runtime_root))
    if args.command == "reference-run":
        raise SystemExit(_reference_run(runtime_root))
    if args.command == "thesis-add":
        raise SystemExit(_thesis_add(args, runtime_root))
    actions = {"doctor": _doctor, "demo": _demo, "status": _status}
    raise SystemExit(actions[args.command](runtime_root))
