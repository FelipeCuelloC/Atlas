from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.company import build_company_dossier
from atlas_finance.company_research import ResearchError, build_research
from atlas_finance.connectors.market_data import MarketDataClient, MarketDataError
from atlas_finance.connectors.sec import SecClient, SecError
from atlas_finance.market import build_market_history
from atlas_finance.ollama_worker import (
    OllamaEvidenceDraft,
    OllamaTransport,
    OllamaWorkerError,
    draft_evidence_brief,
)
from atlas_finance.storage import Warehouse
from atlas_finance.valuation import DEFAULT_SCENARIOS, ValuationScenario


class DailyRunError(RuntimeError):
    """Raised when the daily watchlist configuration is invalid."""


@dataclass(frozen=True)
class DailyOutcome:
    run_id: str
    artifact_dir: Path
    warehouse_path: Path
    summary: dict[str, object]


def run_daily(
    runtime_root: Path,
    *,
    watchlist_path: Path,
    as_of: date,
    sec_client: SecClient,
    market_client: MarketDataClient | None,
    offline: bool = False,
    ollama_model: str | None = None,
    ollama_transport: OllamaTransport | None = None,
    valuation_scenarios: tuple[ValuationScenario, ...] = DEFAULT_SCENARIOS,
    ollama_policy: str = "changes",
    progress: Callable[[str], None] | None = None,
) -> DailyOutcome:
    if ollama_policy not in {"changes", "all"}:
        raise DailyRunError("ollama_policy must be 'changes' or 'all'")
    runtime_root = runtime_root.resolve()
    watchlist = load_watchlist(watchlist_path)
    started = datetime.now(UTC)
    run_id = f"daily-{started.strftime('%Y%m%dT%H%M%S%fZ')}"
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    results: list[dict[str, object]] = []
    tasks: list[dict[str, str]] = []
    drafts: dict[str, OllamaEvidenceDraft] = {}

    def report(ticker_result: dict[str, object]) -> None:
        results.append(ticker_result)
        if progress is not None:
            detail = ticker_result.get("market_error") or ticker_result.get("research_error") or ""
            progress(
                f"{ticker_result['ticker']}: mercado={ticker_result['market']} "
                f"investigación={ticker_result['research']} {detail}".rstrip()
            )

    for ticker in watchlist:
        ticker_result: dict[str, object] = {
            "ticker": ticker,
            "company": "stored" if warehouse.load_company(ticker) else "missing",
            "market": "not_updated",
            "research": "not_run",
            "ollama": "not_requested",
        }
        if not offline:
            try:
                company = build_company_dossier(
                    runtime_root,
                    ticker=ticker,
                    client=sec_client,
                )
                ticker_result["company"] = "updated"
                ticker_result["company_run_id"] = company.run_id
            except SecError as exc:
                ticker_result["company"] = "error"
                ticker_result["company_error"] = str(exc)
        if warehouse.load_company(ticker) is None:
            ticker_result["research"] = "blocked"
            tasks.append(
                {
                    "ticker": ticker,
                    "priority": "high",
                    "task": f"Create the SEC dossier: atlas company {ticker}",
                }
            )
            report(ticker_result)
            continue

        if not offline and market_client is not None:
            try:
                market = build_market_history(
                    runtime_root,
                    symbol=ticker,
                    client=market_client,
                )
                ticker_result["market"] = "updated"
                ticker_result["market_run_id"] = market.run_id
            except MarketDataError as exc:
                ticker_result["market"] = "error"
                ticker_result["market_error"] = str(exc)
        else:
            stored_market = warehouse.load_market_prices(ticker, as_of=as_of.isoformat())
            if stored_market.is_empty():
                ticker_result["market"] = "missing_api_key" if not offline else "missing_cache"
                tasks.append(
                    {
                        "ticker": ticker,
                        "priority": "medium",
                        "task": "Configure the free TIINGO_API_KEY or another approved provider.",
                    }
                )
            else:
                ticker_result["market"] = "stored"

        try:
            research = build_research(
                runtime_root,
                ticker=ticker,
                as_of=as_of,
                client=sec_client,
                offline=offline,
                valuation_scenarios=valuation_scenarios,
            )
            ticker_result["research"] = research.summary["readiness"]
            ticker_result["research_run_id"] = research.run_id
            ticker_result["report"] = str(research.report_path)
            ticker_result["alerts"] = research.summary["alerts"]
            if int(research.summary["alerts"]) > 0:
                severity = research.summary["alert_severity"]
                tasks.append(
                    {
                        "ticker": ticker,
                        "priority": "high" if int(severity["high"]) else "medium",
                        "task": (
                            f"Review {research.summary['alerts']} explainable research alert(s) "
                            "before changing the thesis."
                        ),
                    }
                )
        except ResearchError as exc:
            ticker_result["research"] = "error"
            ticker_result["research_error"] = str(exc)
            tasks.append(
                {
                    "ticker": ticker,
                    "priority": "high",
                    "task": "Resolve the research error and rerun the ticker.",
                }
            )
            report(ticker_result)
            continue

        should_draft = bool(
            ollama_model and (ollama_policy == "all" or int(ticker_result.get("alerts", 0)) > 0)
        )
        if should_draft:
            fragments = warehouse.load_document_fragments(ticker, limit=8)
            try:
                draft = draft_evidence_brief(
                    ticker=ticker,
                    fragments=fragments,
                    model=ollama_model,
                    transport=ollama_transport,
                )
                drafts[ticker] = draft
                ticker_result["ollama"] = "draft_unreviewed"
            except OllamaWorkerError as exc:
                ticker_result["ollama"] = "error"
                ticker_result["ollama_error"] = str(exc)
                tasks.append(
                    {
                        "ticker": ticker,
                        "priority": "low",
                        "task": "Review local Ollama availability or the rejected draft output.",
                    }
                )
        elif ollama_model:
            ticker_result["ollama"] = "skipped_no_material_changes"
        report(ticker_result)

    output_dir = runtime_root / "artifacts" / "daily" / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    draft_dir = output_dir / "ollama_drafts"
    if drafts:
        draft_dir.mkdir()
        for ticker, draft in drafts.items():
            (draft_dir / f"{ticker}.json").write_text(
                json.dumps(asdict(draft), indent=2, sort_keys=True), encoding="utf-8"
            )
    summary: dict[str, object] = {
        "run_id": run_id,
        "generated_at": started.isoformat(),
        "as_of": as_of.isoformat(),
        "mode": "offline" if offline else "update",
        "watchlist": watchlist,
        "tickers": len(watchlist),
        "research_completed": sum(
            item["research"] not in {"not_run", "blocked", "error"} for item in results
        ),
        "drafts_created": len(drafts),
        "ollama_policy": ollama_policy,
        "alerts_created": sum(int(item.get("alerts", 0)) for item in results),
        "tasks_proposed": len(tasks),
        "market_updated": sum(item["market"] == "updated" for item in results),
        "market_errors": [
            {"ticker": item["ticker"], "error": str(item.get("market_error", ""))}
            for item in results
            if item["market"] == "error"
        ],
        "live_trading": False,
    }
    (output_dir / "daily.json").write_text(
        json.dumps({"summary": summary, "results": results}, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    (output_dir / "tasks.json").write_text(
        json.dumps(tasks, indent=2, sort_keys=True), encoding="utf-8"
    )
    warehouse.record_daily_run(
        run_id=run_id,
        generated_at=started.isoformat(),
        mode=str(summary["mode"]),
        watchlist=watchlist,
        summary=summary,
        artifact_dir=str(output_dir.relative_to(runtime_root)),
    )
    return DailyOutcome(run_id, output_dir, warehouse_path, summary)


def load_watchlist(path: Path) -> list[str]:
    try:
        payload = json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DailyRunError(f"Cannot read watchlist {path}: {exc}") from exc
    raw_tickers = payload.get("tickers") if isinstance(payload, dict) else None
    if not isinstance(raw_tickers, list) or not raw_tickers:
        raise DailyRunError("Watchlist must contain a non-empty tickers array")
    tickers: list[str] = []
    for value in raw_tickers:
        if not isinstance(value, str):
            raise DailyRunError("Every watchlist ticker must be text")
        ticker = value.strip().upper()
        if not ticker or len(ticker) > 10 or not ticker.replace(".", "").replace("-", "").isalnum():
            raise DailyRunError(f"Invalid watchlist ticker: {value!r}")
        if ticker not in tickers:
            tickers.append(ticker)
    if len(tickers) > 50:
        raise DailyRunError("Watchlist is limited to 50 tickers per daily run")
    return tickers
