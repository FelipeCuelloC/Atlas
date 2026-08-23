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
from atlas_finance.daily import DailyRunError, run_daily
from atlas_finance.decision_journal import DecisionJournalError, update_decision_journal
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
from atlas_finance.pipeline import run_demo
from atlas_finance.quant.pipeline import QuantRunError, run_quant_baseline
from atlas_finance.research_ops import ResearchOpsError, run_research_operations
from atlas_finance.research_work_queue import (
    ResearchWorkQueueError,
    update_research_work_queue,
)
from atlas_finance.runtime import resolve_runtime_root
from atlas_finance.shadow_portfolio import ShadowPortfolioError, update_shadow_portfolios
from atlas_finance.storage import Warehouse
from atlas_finance.terminal import build_terminal
from atlas_finance.thesis import ThesisError, add_thesis_hypothesis
from atlas_finance.valuation import ValuationError, load_valuation_scenarios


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
        )
    except (DailyRunError, ValuationError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "artifacts": str(outcome.artifact_dir),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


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


def _serve(args: argparse.Namespace, runtime_root: Path) -> int:
    origins = tuple(args.cors_origin) if args.cors_origin else DEFAULT_CORS_ORIGINS
    try:
        serve_local_api(
            runtime_root,
            host=args.host,
            port=args.port,
            allowed_origins=origins,
        )
    except KeyboardInterrupt:
        return 0
    except (LocalApiError, OSError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        return 2
    return 0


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
        "--cors-origin",
        action="append",
        default=None,
        help="allowed local frontend origin; repeat for more than one",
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
    return parser


def main() -> None:
    args = build_parser().parse_args()
    runtime_root = resolve_runtime_root(args.runtime)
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
    if args.command == "research-ops":
        raise SystemExit(_research_operations(args, runtime_root))
    if args.command == "shadow-portfolio":
        raise SystemExit(_shadow_portfolio(args, runtime_root))
    if args.command == "decision-journal":
        raise SystemExit(_decision_journal(args, runtime_root))
    if args.command == "work-queue":
        raise SystemExit(_research_work_queue(args, runtime_root))
    if args.command == "serve":
        raise SystemExit(_serve(args, runtime_root))
    if args.command == "thesis-add":
        raise SystemExit(_thesis_add(args, runtime_root))
    actions = {"doctor": _doctor, "demo": _demo, "status": _status}
    raise SystemExit(actions[args.command](runtime_root))
