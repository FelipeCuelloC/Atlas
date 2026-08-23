from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from atlas_finance import __version__
from atlas_finance.decision_journal import (
    DecisionJournalError,
    DecisionJournalOutcome,
    update_decision_journal,
)
from atlas_finance.quant.forward_validation import (
    ForwardValidationError,
    inspect_forward_ledger,
)
from atlas_finance.quant.pipeline import QuantRunError, run_quant_baseline
from atlas_finance.research_drafts import (
    ResearchDraftError,
    ResearchDraftOutcome,
    update_research_drafts,
)
from atlas_finance.research_work_queue import (
    ResearchWorkQueueError,
    ResearchWorkQueueOutcome,
    update_research_work_queue,
)
from atlas_finance.shadow_portfolio import (
    ShadowPortfolioError,
    ShadowPortfolioOutcome,
    update_shadow_portfolios,
)

OPS_POLICY = "research_only_observe_alert_no_orders"
OPS_LEDGER_SCHEMA = 1


class ResearchOpsError(RuntimeError):
    """Raised when the autonomous research cycle cannot proceed safely."""


@dataclass(frozen=True)
class ResearchOpsConfig:
    schema_version: int
    policy: str
    market_warning_calendar_days: int
    market_blocking_calendar_days: int
    minimum_market_symbols: int
    minimum_free_disk_gb: float
    lock_stale_minutes: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ResearchOpsOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    idempotent_replay: bool


QuantRunner = Callable[..., Any]


def load_research_ops_config(path: Path) -> ResearchOpsConfig:
    expected = {
        "schema_version",
        "policy",
        "market_warning_calendar_days",
        "market_blocking_calendar_days",
        "minimum_market_symbols",
        "minimum_free_disk_gb",
        "lock_stale_minutes",
    }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise TypeError("root must be an object")
        unknown = set(payload) - expected
        missing = expected - set(payload)
        if unknown:
            raise ValueError(f"unknown fields: {', '.join(sorted(unknown))}")
        if missing:
            raise ValueError(f"missing fields: {', '.join(sorted(missing))}")
        config = ResearchOpsConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            market_warning_calendar_days=int(payload["market_warning_calendar_days"]),
            market_blocking_calendar_days=int(payload["market_blocking_calendar_days"]),
            minimum_market_symbols=int(payload["minimum_market_symbols"]),
            minimum_free_disk_gb=float(payload["minimum_free_disk_gb"]),
            lock_stale_minutes=int(payload["lock_stale_minutes"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ResearchOpsError(f"invalid research-operations config {path}: {exc}") from exc
    _validate_config(config)
    return config


def run_research_operations(
    runtime_root: Path,
    *,
    as_of: date,
    operations_config_path: Path,
    watchlist_path: Path,
    quant_config_path: Path,
    strategies_path: Path,
    universe_path: Path,
    capacity_path: Path,
    evidence_path: Path,
    forward_validation_path: Path,
    shadow_portfolio_path: Path | None = None,
    decision_journal_path: Path | None = None,
    work_queue_path: Path | None = None,
    research_drafts_path: Path | None = None,
    now: datetime | None = None,
    quant_runner: QuantRunner = run_quant_baseline,
    draft_transport: Callable[[str, bytes, float], bytes] | None = None,
) -> ResearchOpsOutcome:
    """Run one idempotent, research-only operational cycle."""
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise ResearchOpsError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    config = load_research_ops_config(operations_config_path)
    if research_drafts_path is not None and work_queue_path is None:
        raise ResearchOpsError("research drafts require the work queue contract")
    state_root = runtime_root / "state"
    state_root.mkdir(parents=True, exist_ok=True)

    with _exclusive_lock(
        state_root / "research_operations.lock",
        observed_at=observed_at,
        stale_after=timedelta(minutes=config.lock_stale_minutes),
    ) as stale_lock_recovered:
        preflight = inspect_research_health(runtime_root, as_of=as_of, config=config)
        config_paths = [
            operations_config_path,
            watchlist_path,
            quant_config_path,
            strategies_path,
            universe_path,
            capacity_path,
            evidence_path,
            forward_validation_path,
        ]
        if shadow_portfolio_path is not None:
            config_paths.append(shadow_portfolio_path)
        if decision_journal_path is not None:
            config_paths.append(decision_journal_path)
        if work_queue_path is not None:
            config_paths.append(work_queue_path)
        if research_drafts_path is not None:
            config_paths.append(research_drafts_path)
        config_fingerprint = _configuration_fingerprint(*config_paths)
        input_fingerprint = _hash_json(
            {
                "as_of": as_of.isoformat(),
                "config_fingerprint": config_fingerprint,
                "market_data_fingerprint": preflight["market_data"].get("fingerprint"),
                "warehouse_available": preflight["warehouse"]["available"],
                "forward_chain_verified": preflight["forward_ledger"]["chain_verified"],
            }
        )
        run_key = _hash_json(
            {
                "schema_version": OPS_LEDGER_SCHEMA,
                "as_of": as_of.isoformat(),
                "input_fingerprint": input_fingerprint,
            }
        )
        ledger_path = state_root / "research_operations.jsonl"
        ledger = _load_operations_ledger(ledger_path)
        existing = next((record for record in ledger if record["run_key"] == run_key), None)
        if existing is not None:
            artifact_dir = runtime_root / str(existing["artifact_dir"])
            summary = _read_json_object(artifact_dir / "summary.json")
            return ResearchOpsOutcome(
                run_id=str(existing["run_id"]),
                artifact_dir=artifact_dir,
                summary={**summary, "idempotent_replay": True},
                idempotent_replay=True,
            )

        run_id = (
            f"ops-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-"
            f"{input_fingerprint[:8]}"
        )
        alerts = _health_alerts(preflight, observed_at=observed_at)
        steps: list[dict[str, object]] = [
            {
                "id": "preflight",
                "status": "complete",
                "detail": preflight["status"],
            }
        ]
        blocking = any(bool(alert["blocking"]) for alert in alerts)
        quant_outcome: Any | None = None
        quant_safe = False
        shadow_outcome: ShadowPortfolioOutcome | None = None
        decision_outcome: DecisionJournalOutcome | None = None
        work_outcome: ResearchWorkQueueOutcome | None = None
        draft_outcome: ResearchDraftOutcome | None = None
        if blocking:
            steps.append(
                {
                    "id": "quant_forward_validation",
                    "status": "blocked",
                    "detail": "critical preflight condition",
                }
            )
        else:
            try:
                quant_outcome = quant_runner(
                    runtime_root,
                    watchlist_path=watchlist_path,
                    config_path=quant_config_path,
                    as_of=as_of,
                    strategies_path=strategies_path,
                    universe_path=universe_path,
                    capacity_path=capacity_path,
                    evidence_path=evidence_path,
                    forward_validation_path=forward_validation_path,
                )
                quant_safe = bool(
                    quant_outcome.summary.get("status") == "complete"
                    and quant_outcome.summary.get("research_ready") is True
                    and quant_outcome.summary.get("investment_ready") is False
                    and quant_outcome.summary.get("live_trading") is False
                )
                steps.append(
                    {
                        "id": "quant_forward_validation",
                        "status": "complete" if quant_safe else "blocked",
                        "detail": str(quant_outcome.run_id),
                    }
                )
                if not quant_safe:
                    alerts.append(
                        _alert(
                            "quant_research_not_ready",
                            severity="critical",
                            message=(
                                "The quant cycle did not satisfy the research-only "
                                "readiness contract."
                            ),
                            action="Inspect its blocking audit before running operations again.",
                            observed_at=observed_at,
                            blocking=True,
                        )
                    )
            except (QuantRunError, OSError, ValueError) as exc:
                alerts.append(
                    _alert(
                        "quant_cycle_failed",
                        severity="critical",
                        message=f"Quant research cycle failed: {exc}",
                        action="Inspect the quant artifact inputs and rerun after correction.",
                        observed_at=observed_at,
                        blocking=True,
                    )
                )
                steps.append(
                    {
                        "id": "quant_forward_validation",
                        "status": "failed",
                        "detail": str(exc),
                    }
                )

        if shadow_portfolio_path is not None:
            if quant_safe:
                try:
                    shadow_outcome = update_shadow_portfolios(
                        runtime_root,
                        as_of=as_of,
                        config_path=shadow_portfolio_path,
                        now=observed_at,
                    )
                    steps.append(
                        {
                            "id": "shadow_portfolio",
                            "status": "complete",
                            "detail": shadow_outcome.run_id,
                        }
                    )
                except (ShadowPortfolioError, OSError, ValueError) as exc:
                    alerts.append(
                        _alert(
                            "shadow_portfolio_failed",
                            severity="critical",
                            message=f"Shadow portfolio failed: {exc}",
                            action="Preserve both ledgers and inspect the paper-only audit.",
                            observed_at=observed_at,
                            blocking=True,
                        )
                    )
                    steps.append(
                        {
                            "id": "shadow_portfolio",
                            "status": "failed",
                            "detail": str(exc),
                        }
                    )
            else:
                steps.append(
                    {
                        "id": "shadow_portfolio",
                        "status": "blocked",
                        "detail": "quant research readiness contract not satisfied",
                    }
                )

        if decision_journal_path is not None:
            upstream_safe = quant_safe and (
                shadow_portfolio_path is None or shadow_outcome is not None
            )
            if upstream_safe:
                try:
                    decision_outcome = update_decision_journal(
                        runtime_root,
                        as_of=as_of,
                        config_path=decision_journal_path,
                        now=observed_at,
                    )
                    steps.append(
                        {
                            "id": "decision_journal",
                            "status": "complete",
                            "detail": decision_outcome.run_id,
                        }
                    )
                except (DecisionJournalError, OSError, ValueError) as exc:
                    alerts.append(
                        _alert(
                            "decision_journal_failed",
                            severity="critical",
                            message=f"Decision journal failed: {exc}",
                            action="Preserve the journal and inspect its temporal audit.",
                            observed_at=observed_at,
                            blocking=True,
                        )
                    )
                    steps.append(
                        {
                            "id": "decision_journal",
                            "status": "failed",
                            "detail": str(exc),
                        }
                    )
            else:
                steps.append(
                    {
                        "id": "decision_journal",
                        "status": "blocked",
                        "detail": "upstream research contract not satisfied",
                    }
                )

        if work_queue_path is not None:
            upstream_safe = quant_safe and (
                shadow_portfolio_path is None or shadow_outcome is not None
            ) and (decision_journal_path is None or decision_outcome is not None)
            if upstream_safe:
                try:
                    work_outcome = update_research_work_queue(
                        runtime_root,
                        as_of=as_of,
                        config_path=work_queue_path,
                        now=observed_at,
                    )
                    steps.append(
                        {
                            "id": "research_work_queue",
                            "status": "complete",
                            "detail": work_outcome.run_id,
                        }
                    )
                except (ResearchWorkQueueError, OSError, ValueError) as exc:
                    alerts.append(
                        _alert(
                            "research_work_queue_failed",
                            severity="critical",
                            message=f"Research work queue failed: {exc}",
                            action="Preserve the proposed-task ledger and inspect its audit.",
                            observed_at=observed_at,
                            blocking=True,
                        )
                    )
                    steps.append(
                        {
                            "id": "research_work_queue",
                            "status": "failed",
                            "detail": str(exc),
                        }
                    )
            else:
                steps.append(
                    {
                        "id": "research_work_queue",
                        "status": "blocked",
                        "detail": "upstream research contract not satisfied",
                    }
                )

        if research_drafts_path is not None:
            if work_outcome is not None:
                try:
                    draft_outcome = update_research_drafts(
                        runtime_root,
                        as_of=as_of,
                        config_path=research_drafts_path,
                        work_run_id=work_outcome.run_id,
                        now=observed_at,
                        transport=draft_transport,
                    )
                    draft_status = str(draft_outcome.summary["status"])
                    steps.append(
                        {
                            "id": "local_research_drafts",
                            "status": draft_status,
                            "detail": draft_outcome.run_id,
                        }
                    )
                    if draft_status == "partial":
                        alerts.append(
                            _alert(
                                "local_research_drafts_partial",
                                severity="warning",
                                message=(
                                    "One or more local-model drafts were rejected; "
                                    "no work task was completed."
                                ),
                                action="Inspect the draft errors before the next sealed queue.",
                                observed_at=observed_at,
                                blocking=False,
                            )
                        )
                except (ResearchDraftError, OSError, ValueError) as exc:
                    alerts.append(
                        _alert(
                            "local_research_drafts_failed",
                            severity="critical",
                            message=f"Local research draft batch failed: {exc}",
                            action="Preserve the queue and inspect its evidence bindings.",
                            observed_at=observed_at,
                            blocking=True,
                        )
                    )
                    steps.append(
                        {
                            "id": "local_research_drafts",
                            "status": "failed",
                            "detail": str(exc),
                        }
                    )
            else:
                steps.append(
                    {
                        "id": "local_research_drafts",
                        "status": "blocked",
                        "detail": "sealed research work queue unavailable",
                    }
                )

        postflight = inspect_research_health(runtime_root, as_of=as_of, config=config)
        postflight_alerts = _health_alerts(postflight, observed_at=observed_at)
        existing_alert_ids = {str(alert["id"]) for alert in alerts}
        alerts.extend(
            alert for alert in postflight_alerts if str(alert["id"]) not in existing_alert_ids
        )
        blocking = any(bool(alert["blocking"]) for alert in alerts)
        warning_count = sum(alert["severity"] == "warning" for alert in alerts)
        status = "blocked" if blocking else "degraded" if warning_count else "complete"
        quant_summary = (
            dict(quant_outcome.summary) if quant_outcome is not None else None
        )
        research_ready = bool(
            not blocking
            and quant_summary
            and quant_summary.get("status") == "complete"
            and quant_summary.get("research_ready") is True
        )
        completed_at = datetime.now(UTC)
        summary: dict[str, object] = {
            "schema_version": OPS_LEDGER_SCHEMA,
            "atlas_version": __version__,
            "run_id": run_id,
            "run_key": run_key,
            "status": status,
            "policy": config.policy,
            "as_of": as_of.isoformat(),
            "started_at": observed_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "input_fingerprint": input_fingerprint,
            "stale_lock_recovered": stale_lock_recovered,
            "steps": steps,
            "alerts": {
                "total": len(alerts),
                "critical": sum(alert["severity"] == "critical" for alert in alerts),
                "warning": warning_count,
                "info": sum(alert["severity"] == "info" for alert in alerts),
            },
            "latest_quant_run_id": (
                str(quant_outcome.run_id) if quant_outcome is not None else None
            ),
            "forward_validation": postflight["forward_ledger"],
            "shadow_portfolio": shadow_outcome.payload if shadow_outcome is not None else None,
            "decision_journal": (
                decision_outcome.summary if decision_outcome is not None else None
            ),
            "work_queue": work_outcome.summary if work_outcome is not None else None,
            "research_drafts": draft_outcome.summary if draft_outcome is not None else None,
            "research_ready": research_ready,
            "investment_ready": False,
            "live_trading": False,
            "recommendation": None,
            "automatic_execution": None,
            "idempotent_replay": False,
        }
        audit = _operations_audit(
            summary=summary,
            preflight=preflight,
            postflight=postflight,
            alerts=alerts,
        )
        artifact_dir = runtime_root / "artifacts" / "operations" / run_id
        artifact_dir.mkdir(parents=True, exist_ok=False)
        _write_json(artifact_dir / "config.json", config.to_dict())
        _write_json(artifact_dir / "preflight_health.json", preflight)
        _write_json(artifact_dir / "health.json", postflight)
        _write_json(artifact_dir / "alerts.json", alerts)
        _write_json(artifact_dir / "audit.json", audit)
        _write_json(artifact_dir / "summary.json", summary)
        if shadow_outcome is not None:
            _write_json(artifact_dir / "shadow_portfolio.json", shadow_outcome.payload)
        if decision_outcome is not None:
            _write_json(artifact_dir / "decision_journal.json", decision_outcome.summary)
        if work_outcome is not None:
            _write_json(artifact_dir / "work_queue.json", work_outcome.summary)
        if draft_outcome is not None:
            _write_json(artifact_dir / "research_drafts.json", draft_outcome.summary)
        manifest = {
            "schema_version": OPS_LEDGER_SCHEMA,
            "run_id": run_id,
            "artifact_sha256": {
                path.name: _file_sha256(path)
                for path in sorted(artifact_dir.iterdir())
                if path.is_file()
            },
            "research_only": True,
            "investment_ready": False,
            "live_trading": False,
        }
        _write_json(artifact_dir / "manifest.json", manifest)

        relative_artifact = artifact_dir.relative_to(runtime_root).as_posix()
        previous_hash = str(ledger[-1]["record_hash"]) if ledger else None
        record: dict[str, object] = {
            "schema_version": OPS_LEDGER_SCHEMA,
            "sequence": len(ledger) + 1,
            "run_id": run_id,
            "run_key": run_key,
            "as_of": as_of.isoformat(),
            "status": status,
            "artifact_dir": relative_artifact,
            "input_fingerprint": input_fingerprint,
            "previous_record_hash": previous_hash,
            "policy": OPS_POLICY,
            "investment_ready": False,
            "live_trading": False,
            "recommendation": None,
        }
        record["record_hash"] = _record_hash(record)
        _append_operations_record(ledger_path, ledger, record)
        _atomic_write_json(
            state_root / "research_operations_heartbeat.json",
            {
                "schema_version": OPS_LEDGER_SCHEMA,
                "run_id": run_id,
                "status": status,
                "as_of": as_of.isoformat(),
                "completed_at": completed_at.isoformat(),
                "record_hash": record["record_hash"],
                "research_ready": research_ready,
                "investment_ready": False,
                "live_trading": False,
            },
        )
        return ResearchOpsOutcome(run_id, artifact_dir, summary, False)


def inspect_research_health(
    runtime_root: Path, *, as_of: date, config: ResearchOpsConfig
) -> dict[str, Any]:
    runtime_root = runtime_root.resolve()
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    warehouse: dict[str, object] = {
        "available": warehouse_path.is_file(),
        "path": "data/atlas.duckdb",
    }
    market: dict[str, object] = {
        "status": "missing",
        "latest_date": None,
        "age_calendar_days": None,
        "symbols": 0,
        "rows": 0,
        "fingerprint": None,
    }
    if warehouse_path.is_file():
        try:
            with duckdb.connect(str(warehouse_path), read_only=True) as connection:
                latest_date, symbols, rows = connection.execute(
                    """
                    SELECT max(date), count(DISTINCT symbol), count(*)
                    FROM market_prices_eod_latest
                    WHERE date <= ?
                    """,
                    [as_of],
                ).fetchone()
                fingerprint_rows = connection.execute(
                    """
                    SELECT symbol, date, provider, price_basis, source_hash
                    FROM market_prices_eod_latest
                    WHERE date <= ?
                    ORDER BY symbol, date, provider, price_basis, source_hash
                    """,
                    [as_of],
                ).fetchall()
            age = (as_of - latest_date).days if latest_date is not None else None
            if latest_date is None:
                market_status = "missing"
            elif int(symbols) < config.minimum_market_symbols:
                market_status = "insufficient"
            elif age is not None and age > config.market_blocking_calendar_days:
                market_status = "stale_blocking"
            elif age is not None and age > config.market_warning_calendar_days:
                market_status = "stale_warning"
            else:
                market_status = "fresh"
            market = {
                "status": market_status,
                "latest_date": latest_date.isoformat() if latest_date else None,
                "age_calendar_days": age,
                "symbols": int(symbols),
                "rows": int(rows),
                "fingerprint": _hash_rows(fingerprint_rows),
            }
        except (duckdb.Error, OSError) as exc:
            warehouse["error"] = str(exc)
            market["error"] = str(exc)

    forward_path = runtime_root / "state" / "quant_forward_validation.jsonl"
    try:
        forward = inspect_forward_ledger(forward_path)
    except (ForwardValidationError, OSError) as exc:
        forward = {
            "status": "invalid",
            "chain_verified": False,
            "records": None,
            "chain_tip": None,
            "error": str(exc),
            "investment_ready": False,
            "live_trading": False,
        }
    latest_quant = _latest_quant_projection(runtime_root)
    disk_target = runtime_root if runtime_root.exists() else runtime_root.parent
    try:
        free_disk_gb = round(shutil.disk_usage(disk_target).free / 1024**3, 3)
    except OSError:
        free_disk_gb = None
    statuses = [str(market["status"]), str(forward["status"])]
    overall = (
        "blocked"
        if not warehouse["available"]
        or market["status"] in {"missing", "insufficient", "stale_blocking"}
        or not forward["chain_verified"]
        or (free_disk_gb is not None and free_disk_gb < config.minimum_free_disk_gb)
        else "degraded"
        if "stale_warning" in statuses
        else "healthy"
    )
    return {
        "schema_version": 1,
        "status": overall,
        "as_of": as_of.isoformat(),
        "warehouse": warehouse,
        "market_data": market,
        "forward_ledger": forward,
        "latest_quant": latest_quant,
        "disk": {
            "free_gb": free_disk_gb,
            "minimum_free_gb": config.minimum_free_disk_gb,
        },
        "research_only": True,
        "investment_ready": False,
        "live_trading": False,
    }


def _health_alerts(health: dict[str, Any], *, observed_at: datetime) -> list[dict[str, object]]:
    alerts: list[dict[str, object]] = []
    warehouse = health["warehouse"]
    market = health["market_data"]
    forward = health["forward_ledger"]
    disk = health["disk"]
    if not warehouse["available"]:
        alerts.append(
            _alert(
                "warehouse_missing",
                severity="critical",
                message="The Atlas analytical warehouse is unavailable.",
                action="Run setup and ingest verified market data before research operations.",
                observed_at=observed_at,
                blocking=True,
            )
        )
    if market["status"] in {"missing", "insufficient", "stale_blocking"}:
        alerts.append(
            _alert(
                "market_data_not_operational",
                severity="critical",
                message=f"Market data status is {market['status']}.",
                action="Refresh the approved market source and verify lineage before rerunning.",
                observed_at=observed_at,
                blocking=True,
            )
        )
    elif market["status"] == "stale_warning":
        alerts.append(
            _alert(
                "market_data_aging",
                severity="warning",
                message=f"Market data is {market['age_calendar_days']} calendar days old.",
                action="Schedule an approved market-data refresh.",
                observed_at=observed_at,
                blocking=False,
            )
        )
    if not forward["chain_verified"]:
        alerts.append(
            _alert(
                "forward_ledger_invalid",
                severity="critical",
                message="The prospective validation ledger failed integrity verification.",
                action="Preserve the ledger and investigate its chain before any new forecast.",
                observed_at=observed_at,
                blocking=True,
            )
        )
    free_gb = disk["free_gb"]
    if free_gb is not None and float(free_gb) < float(disk["minimum_free_gb"]):
        alerts.append(
            _alert(
                "disk_space_low",
                severity="critical",
                message=f"Only {free_gb} GB of local disk space remains.",
                action="Free local disk space without deleting the audited runtime history.",
                observed_at=observed_at,
                blocking=True,
            )
        )
    return alerts


def _alert(
    identifier: str,
    *,
    severity: str,
    message: str,
    action: str,
    observed_at: datetime,
    blocking: bool,
) -> dict[str, object]:
    return {
        "id": identifier,
        "severity": severity,
        "message": message,
        "action": action,
        "observed_at": observed_at.isoformat(),
        "blocking": blocking,
        "recommendation": None,
        "live_trading": False,
    }


def _operations_audit(
    *,
    summary: dict[str, object],
    preflight: dict[str, Any],
    postflight: dict[str, Any],
    alerts: list[dict[str, object]],
) -> dict[str, object]:
    checks = [
        _check("policy_research_only", summary["policy"] == OPS_POLICY, True),
        _check("investment_not_enabled", summary["investment_ready"] is False, True),
        _check("live_trading_disabled", summary["live_trading"] is False, True),
        _check("automatic_execution_absent", summary["automatic_execution"] is None, True),
        _check(
            "shadow_orders_absent",
            summary.get("shadow_portfolio") is None
            or (
                isinstance(summary["shadow_portfolio"], dict)
                and summary["shadow_portfolio"].get("orders_sent") == 0
                and summary["shadow_portfolio"].get("broker_connected") is False
            ),
            True,
        ),
        _check(
            "decision_conclusion_absent",
            summary.get("decision_journal") is None
            or (
                isinstance(summary["decision_journal"], dict)
                and summary["decision_journal"].get("automatic_conclusion") is None
                and summary["decision_journal"].get("recommendation") is None
                and summary["decision_journal"].get("investment_ready") is False
            ),
            True,
        ),
        _check(
            "work_queue_execution_absent",
            summary.get("work_queue") is None
            or (
                isinstance(summary["work_queue"], dict)
                and summary["work_queue"].get("tasks_executed") == 0
                and summary["work_queue"].get("automatic_execution") is None
                and summary["work_queue"].get("orders_sent") == 0
            ),
            True,
        ),
        _check(
            "research_drafts_human_review_only",
            summary.get("research_drafts") is None
            or (
                isinstance(summary["research_drafts"], dict)
                and summary["research_drafts"].get("accepted_drafts") == 0
                and summary["research_drafts"].get("work_tasks_completed") == 0
                and summary["research_drafts"].get("external_network_requests") == 0
                and summary["research_drafts"].get("orders_sent") == 0
                and summary["research_drafts"].get("automatic_acceptance") is None
            ),
            True,
        ),
        _check(
            "forward_chain_verified",
            bool(postflight["forward_ledger"]["chain_verified"]),
            True,
        ),
        _check("preflight_recorded", bool(preflight), True),
        _check(
            "no_unreported_critical_alerts",
            not any(alert["severity"] == "critical" for alert in alerts),
            False,
        ),
    ]
    return {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": all(
            bool(check["passed"]) for check in checks if bool(check["blocking"])
        ),
        "checks": checks,
        "research_ready": summary["research_ready"],
        "investment_ready": False,
        "live_trading": False,
        "recommendation": None,
    }


def _check(identifier: str, passed: bool, blocking: bool) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "blocking": blocking}


def _latest_quant_projection(runtime_root: Path) -> dict[str, object] | None:
    root = runtime_root / "artifacts" / "quant"
    if not root.is_dir():
        return None
    for directory in sorted((path for path in root.iterdir() if path.is_dir()), reverse=True):
        path = directory / "summary.json"
        if path.is_file():
            payload = _read_json_object(path)
            return {
                "run_id": payload.get("run_id", directory.name),
                "status": payload.get("status"),
                "as_of": payload.get("as_of"),
                "data_end": payload.get("data_end"),
                "research_ready": payload.get("research_ready", False),
                "investment_ready": False,
                "live_trading": False,
            }
    return None


@contextmanager
def _exclusive_lock(
    path: Path, *, observed_at: datetime, stale_after: timedelta
) -> Iterator[bool]:
    path.parent.mkdir(parents=True, exist_ok=True)
    stale_recovered = False
    token = hashlib.sha256(
        f"{os.getpid()}:{observed_at.isoformat()}:{path}".encode()
    ).hexdigest()
    for attempt in range(2):
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            if attempt or not _recover_stale_lock(path, observed_at, stale_after):
                raise ResearchOpsError(
                    "another research-operations cycle is active or its lock needs review"
                ) from exc
            stale_recovered = True
            continue
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                {"token": token, "pid": os.getpid(), "started_at": observed_at.isoformat()},
                handle,
                sort_keys=True,
            )
        break
    else:  # pragma: no cover - loop is exhaustive by construction
        raise ResearchOpsError("could not acquire the research-operations lock")
    try:
        yield stale_recovered
    finally:
        try:
            payload = _read_json_object(path)
            if payload.get("token") == token:
                path.unlink()
        except (OSError, ResearchOpsError):
            pass


def _recover_stale_lock(path: Path, observed_at: datetime, stale_after: timedelta) -> bool:
    try:
        payload = _read_json_object(path)
        started_at = datetime.fromisoformat(str(payload["started_at"]))
        if started_at.tzinfo is None or observed_at - started_at.astimezone(UTC) <= stale_after:
            return False
        archive_root = path.parent / "stale_locks"
        archive_root.mkdir(parents=True, exist_ok=True)
        digest = _file_sha256(path)[:12]
        path.replace(archive_root / f"{path.stem}-{digest}.json")
        return True
    except (KeyError, OSError, ValueError, ResearchOpsError):
        return False


def _load_operations_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    records: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise ResearchOpsError(f"blank line in operations ledger at {line_number}")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ResearchOpsError(
                f"invalid JSON in operations ledger at line {line_number}"
            ) from exc
        if not isinstance(record, dict):
            raise ResearchOpsError(f"invalid operations record at line {line_number}")
        if record.get("sequence") != line_number:
            raise ResearchOpsError("operations ledger sequence is not contiguous")
        if record.get("previous_record_hash") != previous_hash:
            raise ResearchOpsError("operations ledger chain link is invalid")
        if record.get("record_hash") != _record_hash(record):
            raise ResearchOpsError("operations ledger record hash is invalid")
        if record.get("policy") != OPS_POLICY:
            raise ResearchOpsError("operations ledger policy is invalid")
        if record.get("investment_ready") is not False or record.get("live_trading") is not False:
            raise ResearchOpsError("operations ledger violates research-only invariants")
        previous_hash = str(record["record_hash"])
        records.append(record)
    if len({record["run_key"] for record in records}) != len(records):
        raise ResearchOpsError("operations ledger contains duplicate run keys")
    return records


def _append_operations_record(
    path: Path, records: list[dict[str, object]], record: dict[str, object]
) -> None:
    current = _load_operations_ledger(path)
    current_tip = str(current[-1]["record_hash"]) if current else None
    expected_tip = str(records[-1]["record_hash"]) if records else None
    if current_tip != expected_tip:
        raise ResearchOpsError("operations ledger changed concurrently; append aborted")
    updated = [*current, record]
    body = "".join(
        json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
        for item in updated
    )
    temporary = path.with_suffix(".jsonl.tmp")
    temporary.write_text(body, encoding="utf-8")
    temporary.replace(path)
    verified = _load_operations_ledger(path)
    if verified[-1]["record_hash"] != record["record_hash"]:
        raise ResearchOpsError("operations ledger verification failed after append")


def _configuration_fingerprint(*paths: Path) -> str:
    digest = hashlib.sha256()
    for path in paths:
        resolved = path.resolve()
        if not resolved.is_file():
            raise ResearchOpsError(f"required operations input is missing: {path}")
        digest.update(resolved.name.encode("utf-8"))
        digest.update(resolved.read_bytes())
    return digest.hexdigest()


def _hash_rows(rows: list[tuple[Any, ...]]) -> str:
    digest = hashlib.sha256()
    for row in rows:
        digest.update("|".join(str(value) for value in row).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _record_hash(record: dict[str, object]) -> str:
    payload = {key: value for key, value in record.items() if key != "record_hash"}
    return _hash_json(payload)


def _hash_json(payload: object) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResearchOpsError(f"cannot read JSON object {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ResearchOpsError(f"expected JSON object in {path}")
    return payload


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    _write_json(temporary, payload)
    temporary.replace(path)


def _validate_config(config: ResearchOpsConfig) -> None:
    if config.schema_version != 1:
        raise ResearchOpsError("research-operations schema_version must be 1")
    if config.policy != OPS_POLICY:
        raise ResearchOpsError(f"research-operations policy must be {OPS_POLICY}")
    if config.market_warning_calendar_days < 1:
        raise ResearchOpsError("market warning threshold must be positive")
    if config.market_blocking_calendar_days <= config.market_warning_calendar_days:
        raise ResearchOpsError("market blocking threshold must exceed warning threshold")
    if config.minimum_market_symbols < 1 or config.minimum_market_symbols > 50:
        raise ResearchOpsError("minimum_market_symbols must be between 1 and 50")
    if config.minimum_free_disk_gb <= 0:
        raise ResearchOpsError("minimum_free_disk_gb must be positive")
    if config.lock_stale_minutes < 15:
        raise ResearchOpsError("lock_stale_minutes must be at least 15")
