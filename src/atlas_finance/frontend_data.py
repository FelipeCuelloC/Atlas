from __future__ import annotations

import json
import math
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from atlas_finance.draft_review import REVIEW_POLICY, empty_draft_review_metrics

TICKER_PATTERN = re.compile(r"[A-Z0-9.-]{1,10}")
QUANT_RUN_PATTERN = re.compile(r"quant-[0-9TZ-]{20,40}-[a-f0-9]{8}")
WORLD_RUN_PATTERN = re.compile(r"world-\d{8}T\d{12}Z-[a-f0-9]{8}")
WORLD_AGENT_RUN_PATTERN = re.compile(r"world-agents-\d{8}T\d{12}Z-[a-f0-9]{8}")

COMPANY_RESOURCES = {
    "market": "market_prices.csv",
    "financials": "financial_ratios.csv",
    "evidence": "evidence.csv",
    "valuation": "valuation_scenarios.csv",
    "alerts": "alerts.json",
    "thesis": "thesis.json",
    "manifest": "manifest.json",
}
QUANT_TABLES = {
    "equity": "equity.csv",
    "baseline-monthly": "baseline_equal_weight_monthly.csv",
    "baseline-buy-hold": "baseline_equal_weight_buy_hold.csv",
    "folds": "folds.csv",
    "fold-metrics": "fold_metrics.csv",
    "decisions": "decisions.csv",
    "positions": "positions.csv",
    "trades": "trades.csv",
    "strategy-comparison": "strategy_comparison.csv",
    "strategy-fold-metrics": "strategy_fold_metrics.csv",
    "fundamentals-pit": "fundamentals_pit.csv",
    "capacity-summary": "capacity_summary.csv",
    "capacity-trades": "capacity_trades.csv",
    "optimized-equity": "optimized_equity.csv",
    "optimization-diagnostics": "optimization_diagnostics.csv",
    "execution-impact-summary": "execution_impact_summary.csv",
    "execution-impact-trades": "execution_impact_trades.csv",
    "execution-intraday": "execution_intraday_schedule.csv",
    "robustness-cost": "robustness_cost_scenarios.csv",
    "oos-returns": "oos_returns.csv",
    "statistical-evidence": "statistical_evidence_summary.csv",
    "forward-evaluations": "forward_evaluations.csv",
}
WORLD_TABLES = {
    "sources": "sources.csv",
    "entities": "entities.csv",
    "relations": "relations.csv",
    "events": "events.csv",
    "event-links": "event_links.csv",
    "macro-observations": "macro_observations.csv",
    "trade-flows": "trade_flows.csv",
    "exposures": "exposures.csv",
    "exposure-paths": "exposure_paths.csv",
    "risk-summary": "entity_risk_summary.csv",
}


class FrontendDataError(RuntimeError):
    """Base error for the read-only frontend projection."""


class FrontendDataNotFound(FrontendDataError):
    """Raised when a requested, allow-listed projection does not exist."""


class FrontendDataRequestError(FrontendDataError):
    """Raised when a projection request is invalid."""


class AtlasReadModel:
    """Project Atlas artifacts into stable, JSON-safe frontend contracts."""

    def __init__(self, runtime_root: Path) -> None:
        self.runtime_root = runtime_root.resolve()
        self.artifacts_root = self.runtime_root / "artifacts"
        self._last_monitor: dict[str, object] | None = None

    def phase4_status(self) -> dict[str, object]:
        from atlas_finance.phase4_diagnostics import inspect_phase4

        now = datetime.now(UTC)
        return inspect_phase4(self.runtime_root, as_of=(now - timedelta(hours=5)).date(), now=now)

    def monitor(self) -> dict[str, object]:
        from atlas_finance.market_monitor import build_monitor
        from atlas_finance.runtime import config_root

        payload = _json_safe(build_monitor(self.runtime_root, config_root() / "watchlist.json"))
        if payload["warehouse"] == "busy" and self._last_monitor is not None:
            return {**self._last_monitor, "warehouse": "busy"}
        if payload["warehouse"] == "ok":
            self._last_monitor = payload
        return payload

    def lab_status(self) -> dict[str, object]:
        from atlas_finance.lab import factory

        return factory.status(self.runtime_root)

    def lab_findings(self) -> dict[str, object]:
        from atlas_finance.lab import factory, findings, ledger
        from atlas_finance.runtime import config_root

        try:
            config = factory.load_config(config_root() / "research_lab.json")
            return _json_safe(findings.build_findings(self.runtime_root, config.bar))
        except (factory.LabError, ledger.LabLedgerError) as exc:
            raise FrontendDataError(str(exc)) from exc

    def lab_trials(self, *, limit: int = 100) -> dict[str, object]:
        from atlas_finance.lab import findings, ledger

        try:
            return findings.recent_trials(self.runtime_root, self._limit(limit, maximum=1_000))
        except ledger.LabLedgerError as exc:
            raise FrontendDataError(str(exc)) from exc

    def health(self) -> dict[str, object]:
        warehouse = self.runtime_root / "data" / "atlas.duckdb"
        terminal = self.runtime_root / "terminal" / "terminal.json"
        latest_operations = self._latest_operations_summary()
        latest_shadow = self._latest_shadow_summary()
        latest_decisions = self._latest_decision_summary()
        latest_work = self._latest_work_summary()
        latest_drafts = self._latest_draft_summary()
        latest_draft_preflight = self._latest_draft_preflight_summary()
        latest_draft_review = self._latest_draft_review_summary()
        latest_world = self._latest_world_summary()
        latest_world_agents = self._latest_world_agent_summary()
        latest_phase4 = self._latest_phase4_summary()
        return {
            "status": "ready" if warehouse.exists() else "empty",
            "schema_version": 1,
            "runtime_available": self.runtime_root.exists(),
            "warehouse_available": warehouse.exists(),
            "terminal_available": terminal.exists(),
            "quant_runs": len(self._quant_run_directories()),
            "world_runs": len(self._world_run_directories()),
            "world_status": latest_world.get("status") if latest_world else None,
            "world_agents_status": (
                latest_world_agents.get("status") if latest_world_agents else None
            ),
            "operations_status": latest_operations.get("status") if latest_operations else None,
            "shadow_status": latest_shadow.get("status") if latest_shadow else None,
            "phase4_status": latest_phase4.get("status") if latest_phase4 else None,
            "decision_journal_status": (
                latest_decisions.get("status") if latest_decisions else None
            ),
            "work_queue_status": latest_work.get("status") if latest_work else None,
            "research_drafts_status": (latest_drafts.get("status") if latest_drafts else None),
            "draft_preflight_status": (
                latest_draft_preflight.get("status") if latest_draft_preflight else None
            ),
            "draft_review_status": (
                latest_draft_review.get("status")
                if latest_draft_review
                else "awaiting_human_review"
            ),
            "research_only": True,
            "investment_ready": False,
            "live_trading": False,
        }

    def status(self) -> dict[str, object]:
        terminal = self._optional_json(self.runtime_root / "terminal" / "terminal.json")
        latest_quant = self._latest_quant_summary()
        latest_audit = self._latest_named_json(
            self.artifacts_root / "audits", filename="audit.json"
        )
        latest_daily = self._latest_named_json(self.artifacts_root / "daily", filename="daily.json")
        latest_operations = self._latest_operations_summary()
        latest_shadow = self._latest_shadow_summary()
        latest_decisions = self._latest_decision_summary()
        latest_work = self._latest_work_summary()
        latest_drafts = self._latest_draft_summary()
        latest_draft_preflight = self._latest_draft_preflight_summary()
        latest_draft_review = self._latest_draft_review_summary()
        latest_world = self._latest_world_summary()
        latest_world_agents = self._latest_world_agent_summary()
        latest_phase4 = self._latest_phase4_summary()
        companies = terminal.get("companies", []) if isinstance(terminal, dict) else []
        return {
            "schema_version": 1,
            "system": {
                "status": "ready" if terminal or latest_quant else "empty",
                "research_only": True,
                "investment_ready": False,
                "live_trading": False,
            },
            "watchlist": {
                "tickers": terminal.get("watchlist", []) if terminal else [],
                "companies": len(companies),
                "dossiers_ready": terminal.get("dossiers_ready", 0) if terminal else 0,
                "research_ready": terminal.get("research_ready", 0) if terminal else 0,
                "research_partial": terminal.get("research_partial", 0) if terminal else 0,
                "open_alerts": terminal.get("open_alerts", 0) if terminal else 0,
                "generated_at": terminal.get("generated_at") if terminal else None,
            },
            "quant": latest_quant,
            "stage2_audit": latest_audit,
            "daily": latest_daily,
            "operations": latest_operations,
            "shadow": latest_shadow,
            "phase4": latest_phase4,
            "decision_journal": latest_decisions,
            "work_queue": latest_work,
            "research_drafts": latest_drafts,
            "draft_preflight": latest_draft_preflight,
            "draft_review": latest_draft_review,
            "world": latest_world,
            "world_agents": latest_world_agents,
        }

    def watchlist(self) -> dict[str, object]:
        terminal_path = self.runtime_root / "terminal" / "terminal.json"
        terminal = self._required_json(terminal_path)
        companies = terminal.get("companies")
        if not isinstance(companies, list):
            raise FrontendDataError("terminal.json has no companies array")
        return {
            "schema_version": 1,
            "generated_at": terminal.get("generated_at"),
            "summary": {
                "dossiers_ready": terminal.get("dossiers_ready", 0),
                "research_ready": terminal.get("research_ready", 0),
                "research_partial": terminal.get("research_partial", 0),
                "open_alerts": terminal.get("open_alerts", 0),
                "live_trading": False,
            },
            "companies": companies,
        }

    def company(self, ticker: str) -> dict[str, object]:
        ticker = self._ticker(ticker)
        terminal = self._optional_json(self.runtime_root / "terminal" / "terminal.json")
        terminal_row = next(
            (
                row
                for row in terminal.get("companies", [])
                if isinstance(row, dict) and row.get("ticker") == ticker
            ),
            None,
        )
        research_dir = self._latest_research_directory(ticker)
        summary = self._required_json(research_dir / "summary.json")
        available = [
            name
            for name, filename in COMPANY_RESOURCES.items()
            if (research_dir / filename).is_file()
        ]
        return {
            "schema_version": 1,
            "ticker": ticker,
            "terminal": terminal_row,
            "research": summary,
            "resources": available,
            "artifact_id": research_dir.name,
            "research_only": True,
            "recommendation": None,
            "live_trading": False,
        }

    def company_resource(
        self,
        ticker: str,
        resource: str,
        *,
        offset: int = 0,
        limit: int = 500,
    ) -> dict[str, object]:
        ticker = self._ticker(ticker)
        filename = COMPANY_RESOURCES.get(resource)
        if filename is None:
            raise FrontendDataNotFound(f"unknown company resource: {resource}")
        path = self._latest_research_directory(ticker) / filename
        return self._resource_payload(path, offset=offset, limit=limit)

    def quant_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        runs: list[dict[str, object]] = []
        for directory in self._quant_run_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            manifest = self._optional_json(directory / "manifest.json")
            if not summary:
                continue
            metrics = summary.get("factor_metrics", {})
            runs.append(
                {
                    "run_id": summary.get("run_id", directory.name),
                    "status": summary.get("status"),
                    "strategy": summary.get("strategy"),
                    "as_of": summary.get("as_of"),
                    "universe": summary.get("universe", []),
                    "research_ready": summary.get("research_ready", False),
                    "investment_ready": False,
                    "live_trading": False,
                    "metrics": metrics,
                    "data_sha256": manifest.get("data_sha256"),
                    "core_fingerprint": manifest.get("core_fingerprint"),
                }
            )
        return {"schema_version": 1, "count": len(runs), "runs": runs}

    def quant_run(self, run_id: str) -> dict[str, object]:
        directory = self._quant_run_directory(run_id)
        documents = {
            name: self._optional_json(directory / filename)
            for name, filename in {
                "summary": "summary.json",
                "metrics": "metrics.json",
                "validation": "validation.json",
                "stress_tests": "stress_tests.json",
                "audit": "audit.json",
                "latest_portfolio": "latest_portfolio.json",
                "manifest": "manifest.json",
                "config": "config.json",
                "dataset": "dataset_manifest.json",
                "strategy_registry": "strategy_registry.json",
                "tournament": "tournament.json",
                "monitoring": "monitoring.json",
                "universe_contract": "universe_contract.json",
                "capacity": "capacity.json",
                "optimization": "optimization.json",
                "execution_impact": "execution_impact.json",
                "evidence_contract": "evidence_contract.json",
                "statistical_evidence": "statistical_evidence.json",
                "forward_validation": "forward_validation.json",
                "forward_record": "forward_record.json",
            }.items()
        }
        if not documents["summary"]:
            raise FrontendDataNotFound(f"quant run has no summary: {run_id}")
        return {
            "schema_version": 1,
            "run_id": run_id,
            **documents,
            "tables": [
                name for name, filename in QUANT_TABLES.items() if (directory / filename).is_file()
            ],
            "investment_ready": False,
            "live_trading": False,
        }

    def quant_table(
        self,
        run_id: str,
        table: str,
        *,
        offset: int = 0,
        limit: int = 2_000,
    ) -> dict[str, object]:
        filename = QUANT_TABLES.get(table)
        if filename is None:
            raise FrontendDataNotFound(f"unknown quant table: {table}")
        path = self._quant_run_directory(run_id) / filename
        payload = self._resource_payload(path, offset=offset, limit=limit)
        if table == "strategy-comparison":
            reference = self._equal_weight_comparison(run_id)
            if reference is not None:
                index = payload["meta"]["total"]
                if offset <= index < offset + limit:
                    payload["data"].append(reference)
                payload["meta"]["total"] = index + 1
                payload["meta"]["returned"] = len(payload["data"])
                payload["meta"]["has_more"] = offset + len(payload["data"]) < index + 1
        if table == "statistical-evidence":
            budget = self.quant_search_budget(run_id)
            for row in payload["data"]:
                row["sealed_cohort_deflated_sharpe_probability"] = row.get(
                    "deflated_sharpe_probability"
                )
                row["deflated_sharpe_probability"] = None
                row["search_correction_status"] = budget["status"]
            payload["search_budget"] = budget
        return payload

    def _equal_weight_comparison(self, run_id: str) -> dict[str, object] | None:
        from atlas_finance.quant.metrics import summarize_returns

        directory = self._quant_run_directory(run_id)
        baseline = directory / "baseline_equal_weight_monthly.csv"
        summary = self._required_json(directory / "summary.json")
        window = summary.get("tournament", {}).get("common_evaluation_window", {})
        if not baseline.is_file() or not window.get("start_date") or not window.get("end_date"):
            return None
        try:
            frame = pl.read_csv(baseline, try_parse_dates=True)
            frame = frame.filter(
                (pl.col("date") >= date.fromisoformat(window["start_date"]))
                & (pl.col("date") <= date.fromisoformat(window["end_date"]))
            )
            metrics = summarize_returns(
                frame,
                return_column="net_return",
                cost_column="transaction_cost",
                turnover_column="turnover",
            )
        except (ValueError, pl.exceptions.PolarsError) as exc:
            raise FrontendDataError(
                f"No se puede reconstruir la referencia de igual peso: {exc}"
            ) from exc
        return {
            "strategy_id": "equal_weight_monthly",
            "label": "Igual peso mensual · referencia",
            "role": "reference",
            "status": metrics["status"],
            "common_window_cagr": metrics.get("cagr"),
            "common_window_sharpe": metrics.get("sharpe_zero_risk_free"),
            "common_window_max_drawdown": metrics.get("max_drawdown"),
            "common_window_annualized_turnover": metrics.get("annualized_turnover"),
            "common_window_observations": metrics["observations"],
            "retrospective_diagnostic_only": True,
            "recommendation": None,
            "investment_ready": False,
            "live_trading": False,
        }

    def quant_search_budget(self, run_id: str) -> dict[str, object]:
        from atlas_finance.lab.ledger import LabLedgerError
        from atlas_finance.search_budget import project_search_budget

        contract = (
            self._optional_json(self._quant_run_directory(run_id) / "evidence_contract.json") or {}
        )
        try:
            return project_search_budget(
                self.runtime_root,
                declared=int(contract.get("declared_total_trials", 0)),
                candidate_count=len(contract.get("strategy_ids", [])),
            )
        except (LabLedgerError, ValueError) as exc:
            raise FrontendDataError(
                f"No se puede verificar el presupuesto de búsqueda: {exc}"
            ) from exc

    def reference_status(self) -> dict[str, object]:
        from atlas_finance.market_calendar import MarketCalendarError
        from atlas_finance.reference import ReferenceError, status

        try:
            return status(self.runtime_root)
        except (ReferenceError, MarketCalendarError) as exc:
            raise FrontendDataError(str(exc)) from exc

    def economic_brain_status(self) -> dict[str, object]:
        from atlas_finance.economic_brain import status

        return status()

    def world_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        runs = [
            summary
            for directory in self._world_run_directories()[:limit]
            if (summary := self._optional_json(directory / "summary.json")) is not None
        ]
        return {
            "schema_version": 1,
            "count": len(runs),
            "runs": runs,
            "research_only": True,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_world(self) -> dict[str, object]:
        directories = self._world_run_directories()
        if not directories:
            raise FrontendDataNotFound("no world-intelligence run is available")
        return self.world_run(directories[0].name)

    def world_run(self, run_id: str) -> dict[str, object]:
        directory = self._world_run_directory(run_id)
        summary = self._required_json(directory / "summary.json")
        agent_run = self._world_agent_for_world_run(run_id)
        return {
            "schema_version": 1,
            "run_id": run_id,
            "summary": summary,
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "config": self._required_json(directory / "config.json"),
            "risk_summary": self._table_preview(directory / "entity_risk_summary.csv", 200),
            "events": self._table_preview(directory / "events.csv", 100),
            "trade_flows": self._table_preview(directory / "trade_flows.csv", 200),
            "world_agents": self.world_agent_run(agent_run.name) if agent_run else None,
            "tables": [
                name for name, filename in WORLD_TABLES.items() if (directory / filename).is_file()
            ],
            "research_only": True,
            "recommendation": None,
            "investment_ready": False,
            "live_trading": False,
        }

    def world_table(
        self,
        run_id: str,
        table: str,
        *,
        offset: int = 0,
        limit: int = 2_000,
    ) -> dict[str, object]:
        filename = WORLD_TABLES.get(table)
        if filename is None:
            raise FrontendDataNotFound(f"unknown world table: {table}")
        return self._resource_payload(
            self._world_run_directory(run_id) / filename,
            offset=offset,
            limit=limit,
        )

    def world_agent_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        runs = [
            summary
            for directory in self._world_agent_directories()[:limit]
            if (summary := self._optional_json(directory / "summary.json")) is not None
        ]
        return {
            "schema_version": 1,
            "count": len(runs),
            "runs": runs,
            "research_only": True,
            "human_review_required": True,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_world_agents(self) -> dict[str, object]:
        directories = self._world_agent_directories()
        if not directories:
            raise FrontendDataNotFound("no world-agent run is available")
        return self.world_agent_run(directories[0].name)

    def world_agent_run(self, run_id: str) -> dict[str, object]:
        directory = self._world_agent_run_directory(run_id)
        return {
            "schema_version": 1,
            "run_id": run_id,
            "summary": self._required_json(directory / "summary.json"),
            "proposals": self._required_json_value(directory / "proposals.json"),
            "evidence_packages": self._required_json_value(directory / "evidence_packages.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "research_only": True,
            "human_review_required": True,
            "accepted_proposals": 0,
            "work_completed": 0,
            "recommendation": None,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_audit(self) -> dict[str, object]:
        audit = self._latest_named_json(self.artifacts_root / "audits", filename="audit.json")
        if audit is None:
            raise FrontendDataNotFound("no Stage 2 audit is available")
        return {"schema_version": 1, "stage": 2, "audit": audit}

    def automation_runs(self, *, limit: int = 20) -> dict[str, object]:
        limit = self._limit(limit, maximum=100)
        root = self.artifacts_root / "daily"
        rows: list[dict[str, object]] = []
        if root.is_dir():
            for directory in self._sorted_directories(root)[:limit]:
                payload = self._optional_json(directory / "daily.json")
                if payload:
                    summary = payload.get("summary")
                    rows.append(summary if isinstance(summary, dict) else payload)
        return {"schema_version": 1, "count": len(rows), "runs": rows}

    def operations_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        rows: list[dict[str, object]] = []
        for directory in self._operations_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            if summary:
                rows.append(summary)
        return {
            "schema_version": 1,
            "count": len(rows),
            "runs": rows,
            "research_only": True,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_operations(self) -> dict[str, object]:
        directories = self._operations_directories()
        if not directories:
            raise FrontendDataNotFound("no research-operations run is available")
        directory = directories[0]
        return {
            "schema_version": 1,
            "run_id": directory.name,
            "summary": self._required_json(directory / "summary.json"),
            "health": self._required_json(directory / "health.json"),
            "alerts": self._required_json_value(directory / "alerts.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "research_only": True,
            "investment_ready": False,
            "live_trading": False,
        }

    def shadow_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        rows: list[dict[str, object]] = []
        for directory in self._shadow_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            if summary:
                rows.append(summary)
        return {
            "schema_version": 1,
            "count": len(rows),
            "runs": rows,
            "broker_connected": False,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_shadow(self) -> dict[str, object]:
        directories = self._shadow_directories()
        if not directories:
            raise FrontendDataNotFound("no shadow-portfolio run is available")
        directory = directories[0]
        return {
            "schema_version": 1,
            "run_id": directory.name,
            "summary": self._required_json(directory / "summary.json"),
            "accounts": self._required_json_value(directory / "accounts.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "broker_connected": False,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def phase4_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        rows: list[dict[str, object]] = []
        for directory in self._phase4_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            if summary:
                rows.append(summary)
        return {
            "schema_version": 1,
            "count": len(rows),
            "runs": rows,
            "automatic_promotion": False,
            "pilot_authorized": False,
            "broker_connected": False,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_phase4(self) -> dict[str, object]:
        directories = self._phase4_directories()
        if not directories:
            raise FrontendDataNotFound("no Phase 4 controlled-operation run is available")
        directory = directories[0]
        summary = self._required_json(directory / "summary.json")
        components = self._required_json(directory / "components.json")
        paper = self._component_summary("paper_sessions", components.get("paper_session_run_id"))
        continuity = self._component_summary(
            "session_continuity", components.get("continuity_run_id")
        )
        reconciliation = self._component_summary(
            "paper_reconciliation", components.get("reconciliation_run_id")
        )
        controls = self._component_summary("control_plane", components.get("control_run_id"))
        promotion = self._component_summary("promotion_gate", components.get("promotion_run_id"))
        promotion_dir = self.artifacts_root / "promotion_gate" / str(components["promotion_run_id"])
        control_dir = self.artifacts_root / "control_plane" / str(components["control_run_id"])
        return {
            "schema_version": 1,
            "run_id": directory.name,
            "summary": summary,
            "components": components,
            "paper_sessions": paper,
            "session_continuity": continuity,
            "reconciliation": reconciliation,
            "controls": controls,
            "promotion": promotion,
            "requirements": self._required_json_value(promotion_dir / "requirements.json"),
            "breaches": self._required_json_value(control_dir / "breaches.json"),
            "permissions": self._required_json(control_dir / "permissions.json"),
            "operator_identity": self._required_json(control_dir / "operator_identity.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "automatic_promotion": False,
            "pilot_authorized": False,
            "broker_connected": False,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def decision_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        rows: list[dict[str, object]] = []
        for directory in self._decision_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            if summary:
                rows.append(summary)
        return {
            "schema_version": 1,
            "count": len(rows),
            "runs": rows,
            "calibration_claim": None,
            "recommendation": None,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_decisions(self) -> dict[str, object]:
        directories = self._decision_directories()
        if not directories:
            raise FrontendDataNotFound("no decision-journal run is available")
        directory = directories[0]
        return {
            "schema_version": 1,
            "run_id": directory.name,
            "summary": self._required_json(directory / "summary.json"),
            "hypotheses": self._required_json_value(directory / "hypotheses.json"),
            "calibration": self._required_json(directory / "calibration.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "calibration_claim": None,
            "recommendation": None,
            "investment_ready": False,
            "live_trading": False,
        }

    def work_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        rows: list[dict[str, object]] = []
        for directory in self._work_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            if summary:
                rows.append(summary)
        return {
            "schema_version": 1,
            "count": len(rows),
            "runs": rows,
            "tasks_executed": 0,
            "automatic_execution": None,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_work(self) -> dict[str, object]:
        directories = self._work_directories()
        if not directories:
            raise FrontendDataNotFound("no research work queue is available")
        directory = directories[0]
        return {
            "schema_version": 1,
            "run_id": directory.name,
            "summary": self._required_json(directory / "summary.json"),
            "tasks": self._required_json_value(directory / "tasks.json"),
            "sources": self._required_json_value(directory / "sources.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "tasks_executed": 0,
            "automatic_execution": None,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def draft_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        rows: list[dict[str, object]] = []
        for directory in self._draft_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            if summary:
                rows.append(summary)
        return {
            "schema_version": 1,
            "count": len(rows),
            "runs": rows,
            "accepted_drafts": 0,
            "work_tasks_completed": 0,
            "external_network_requests": 0,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_drafts(self) -> dict[str, object]:
        directories = self._draft_directories()
        if not directories:
            raise FrontendDataNotFound("no local research draft batch is available")
        directory = directories[0]
        return {
            "schema_version": 1,
            "run_id": directory.name,
            "summary": self._required_json(directory / "summary.json"),
            "drafts": self._required_json_value(directory / "drafts.json"),
            "errors": self._required_json_value(directory / "errors.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "accepted_drafts": 0,
            "work_tasks_completed": 0,
            "external_network_requests": 0,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def draft_preflight_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        rows: list[dict[str, object]] = []
        for directory in self._draft_preflight_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            if summary:
                rows.append(summary)
        return {
            "schema_version": 1,
            "count": len(rows),
            "runs": rows,
            "model_requests": 0,
            "external_network_requests": 0,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_draft_preflight(self) -> dict[str, object]:
        directories = self._draft_preflight_directories()
        if not directories:
            raise FrontendDataNotFound("no draft evidence preflight is available")
        directory = directories[0]
        return {
            "schema_version": 1,
            "run_id": directory.name,
            "summary": self._required_json(directory / "summary.json"),
            "evidence_packages": self._required_json_value(directory / "evidence_packages.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "model_requests": 0,
            "external_network_requests": 0,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def draft_review_runs(self, *, limit: int = 50) -> dict[str, object]:
        limit = self._limit(limit, maximum=200)
        rows: list[dict[str, object]] = []
        for directory in self._draft_review_directories()[:limit]:
            summary = self._optional_json(directory / "summary.json")
            if summary:
                rows.append(summary)
        return {
            "schema_version": 1,
            "count": len(rows),
            "runs": rows,
            "source_drafts_accepted": 0,
            "work_tasks_completed": 0,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def latest_draft_reviews(self) -> dict[str, object]:
        directories = self._draft_review_directories()
        if not directories:
            return {
                "schema_version": 1,
                "status": "awaiting_human_review",
                "policy": REVIEW_POLICY,
                "latest_review": None,
                "metrics": empty_draft_review_metrics(),
                "audit": None,
                "source_drafts_accepted": 0,
                "work_tasks_completed": 0,
                "external_network_requests": 0,
                "orders_sent": 0,
                "investment_ready": False,
                "live_trading": False,
            }
        directory = directories[0]
        return {
            "schema_version": 1,
            "status": "complete",
            "policy": REVIEW_POLICY,
            "latest_review": self._required_json(directory / "review.json"),
            "metrics": self._required_json(directory / "metrics.json"),
            "audit": self._required_json(directory / "audit.json"),
            "manifest": self._required_json(directory / "manifest.json"),
            "source_drafts_accepted": 0,
            "work_tasks_completed": 0,
            "external_network_requests": 0,
            "orders_sent": 0,
            "investment_ready": False,
            "live_trading": False,
        }

    def _latest_operations_summary(self) -> dict[str, object] | None:
        directories = self._operations_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_shadow_summary(self) -> dict[str, object] | None:
        directories = self._shadow_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_phase4_summary(self) -> dict[str, object] | None:
        directories = self._phase4_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_decision_summary(self) -> dict[str, object] | None:
        directories = self._decision_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_work_summary(self) -> dict[str, object] | None:
        directories = self._work_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_draft_summary(self) -> dict[str, object] | None:
        directories = self._draft_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_draft_preflight_summary(self) -> dict[str, object] | None:
        directories = self._draft_preflight_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_draft_review_summary(self) -> dict[str, object] | None:
        directories = self._draft_review_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_quant_summary(self) -> dict[str, object] | None:
        directories = self._quant_run_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_world_summary(self) -> dict[str, object] | None:
        directories = self._world_run_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_world_agent_summary(self) -> dict[str, object] | None:
        directories = self._world_agent_directories()
        return self._optional_json(directories[0] / "summary.json") if directories else None

    def _latest_research_directory(self, ticker: str) -> Path:
        root = self.artifacts_root / "research" / ticker
        directories = [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith(f"research-{ticker}-") and (path / "summary.json").is_file()
        ]
        if not directories:
            raise FrontendDataNotFound(f"no research artifact is available for {ticker}")
        return directories[0]

    def _quant_run_directories(self) -> list[Path]:
        root = self.artifacts_root / "quant"
        return [
            path
            for path in self._sorted_directories(root)
            if QUANT_RUN_PATTERN.fullmatch(path.name)
        ]

    def _world_run_directories(self) -> list[Path]:
        root = self.artifacts_root / "world"
        return [
            path
            for path in self._sorted_directories(root)
            if WORLD_RUN_PATTERN.fullmatch(path.name) and (path / "summary.json").is_file()
        ]

    def _world_agent_directories(self) -> list[Path]:
        root = self.artifacts_root / "world_agents"
        return [
            path
            for path in self._sorted_directories(root)
            if WORLD_AGENT_RUN_PATTERN.fullmatch(path.name) and (path / "summary.json").is_file()
        ]

    def _world_agent_for_world_run(self, world_run_id: str) -> Path | None:
        for directory in self._world_agent_directories():
            summary = self._optional_json(directory / "summary.json")
            if summary and summary.get("world_run_id") == world_run_id:
                return directory
        return None

    def _operations_directories(self) -> list[Path]:
        root = self.artifacts_root / "operations"
        return [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith("ops-") and (path / "summary.json").is_file()
        ]

    def _shadow_directories(self) -> list[Path]:
        root = self.artifacts_root / "shadow"
        return [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith("shadow-") and (path / "summary.json").is_file()
        ]

    def _phase4_directories(self) -> list[Path]:
        root = self.artifacts_root / "phase4"
        return [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith("phase4-") and (path / "summary.json").is_file()
        ]

    def _component_summary(self, kind: str, run_id: object) -> dict[str, object]:
        if not isinstance(run_id, str) or not run_id:
            raise FrontendDataError(f"Phase 4 component id is invalid: {kind}")
        root = (self.artifacts_root / kind).resolve()
        directory = (root / run_id).resolve()
        if directory.parent != root or not directory.is_dir():
            raise FrontendDataNotFound(f"Phase 4 component is unavailable: {kind}")
        return self._required_json(directory / "summary.json")

    def _decision_directories(self) -> list[Path]:
        root = self.artifacts_root / "decisions"
        return [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith("decisions-") and (path / "summary.json").is_file()
        ]

    def _work_directories(self) -> list[Path]:
        root = self.artifacts_root / "work"
        return [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith("work-") and (path / "summary.json").is_file()
        ]

    def _draft_directories(self) -> list[Path]:
        root = self.artifacts_root / "drafts"
        return [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith("drafts-") and (path / "summary.json").is_file()
        ]

    def _draft_preflight_directories(self) -> list[Path]:
        root = self.artifacts_root / "draft-preflight"
        directories = [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith("preflight-") and (path / "summary.json").is_file()
        ]
        return sorted(
            directories,
            key=lambda path: (
                str(self._required_json(path / "summary.json").get("generated_at", "")),
                path.name,
            ),
            reverse=True,
        )

    def _draft_review_directories(self) -> list[Path]:
        root = self.artifacts_root / "draft-reviews"
        return [
            path
            for path in self._sorted_directories(root)
            if path.name.startswith("review-") and (path / "summary.json").is_file()
        ]

    def _quant_run_directory(self, run_id: str) -> Path:
        if not QUANT_RUN_PATTERN.fullmatch(run_id):
            raise FrontendDataNotFound("invalid quant run identifier")
        root = (self.artifacts_root / "quant").resolve()
        directory = (root / run_id).resolve()
        if directory.parent != root or not directory.is_dir():
            raise FrontendDataNotFound(f"quant run does not exist: {run_id}")
        return directory

    def _world_run_directory(self, run_id: str) -> Path:
        if not WORLD_RUN_PATTERN.fullmatch(run_id):
            raise FrontendDataNotFound("invalid world run identifier")
        root = (self.artifacts_root / "world").resolve()
        directory = (root / run_id).resolve()
        if directory.parent != root or not directory.is_dir():
            raise FrontendDataNotFound(f"world run does not exist: {run_id}")
        return directory

    def _world_agent_run_directory(self, run_id: str) -> Path:
        if not WORLD_AGENT_RUN_PATTERN.fullmatch(run_id):
            raise FrontendDataNotFound("invalid world-agent run identifier")
        root = (self.artifacts_root / "world_agents").resolve()
        directory = (root / run_id).resolve()
        if directory.parent != root or not directory.is_dir():
            raise FrontendDataNotFound(f"world-agent run does not exist: {run_id}")
        return directory

    def _table_preview(self, path: Path, limit: int) -> list[dict[str, object]]:
        payload = self._resource_payload(path, offset=0, limit=limit)
        data = payload.get("data")
        if not isinstance(data, list):
            raise FrontendDataError(f"expected a table in {path.name}")
        return data

    def _resource_payload(self, path: Path, *, offset: int, limit: int) -> dict[str, object]:
        offset, limit = self._page(offset, limit)
        if not path.is_file():
            raise FrontendDataNotFound(f"artifact is unavailable: {path.name}")
        if path.suffix == ".json":
            return {
                "schema_version": 1,
                "resource": path.stem,
                "data": self._required_json_value(path),
            }
        # The frontend contract transports dates as ISO text. Keeping CSV date columns as strings
        # also avoids making the read-only API depend on the host's optional timezone database.
        frame = pl.read_csv(path, infer_schema_length=None, try_parse_dates=False)
        total = frame.height
        page = frame.slice(offset, limit)
        return {
            "schema_version": 1,
            "resource": path.stem,
            "meta": {
                "total": total,
                "offset": offset,
                "limit": limit,
                "returned": page.height,
                "has_more": offset + page.height < total,
            },
            "data": _json_safe(page.to_dicts()),
        }

    def _latest_named_json(self, root: Path, *, filename: str) -> dict[str, object] | None:
        for directory in self._sorted_directories(root):
            payload = self._optional_json(directory / filename)
            if payload is not None:
                return payload
        return None

    @staticmethod
    def _sorted_directories(root: Path) -> list[Path]:
        if not root.is_dir():
            return []
        return sorted((path for path in root.iterdir() if path.is_dir()), reverse=True)

    @staticmethod
    def _optional_json(path: Path) -> dict[str, Any] | None:
        if not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise FrontendDataError(f"expected a JSON object in {path.name}")
        return payload

    def _required_json(self, path: Path) -> dict[str, Any]:
        payload = self._optional_json(path)
        if payload is None:
            raise FrontendDataNotFound(f"artifact is unavailable: {path.name}")
        return payload

    @staticmethod
    def _required_json_value(path: Path) -> Any:
        if not path.is_file():
            raise FrontendDataNotFound(f"artifact is unavailable: {path.name}")
        return _json_safe(json.loads(path.read_text(encoding="utf-8")))

    @staticmethod
    def _ticker(value: str) -> str:
        ticker = value.strip().upper()
        if not TICKER_PATTERN.fullmatch(ticker):
            raise FrontendDataNotFound("invalid ticker")
        return ticker

    @staticmethod
    def _limit(value: int, *, maximum: int) -> int:
        if value < 1 or value > maximum:
            raise FrontendDataRequestError(f"limit must be between 1 and {maximum}")
        return value

    @classmethod
    def _page(cls, offset: int, limit: int) -> tuple[int, int]:
        if offset < 0:
            raise FrontendDataRequestError("offset cannot be negative")
        return offset, cls._limit(limit, maximum=10_000)


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value
