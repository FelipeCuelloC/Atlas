"""Read-only, fail-closed diagnosis of the current Phase 4 installation."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from atlas_finance.control_plane import _read_control_ledger
from atlas_finance.forward_quarantine import (
    QUARANTINE_LEDGER,
    quarantine_summary,
    quarantined_forecasts,
    read_quarantine_ledger,
)
from atlas_finance.limit_coherence import inspect_limit_coherence
from atlas_finance.market_calendar import CALENDAR_VERSION, MarketCalendarError, due_market_dates
from atlas_finance.operator_identity import operator_identity_status
from atlas_finance.paper_lifecycle import account_closures
from atlas_finance.paper_sessions import (
    _recapture_audit,
    _session_candidates,
    load_paper_session_config,
)
from atlas_finance.promotion_gate import (
    _effective_approvals,
    _read_approval_ledger,
    _read_verified_csv,
    load_promotion_config,
)
from atlas_finance.quant.forward_validation import read_forward_records
from atlas_finance.runtime import repository_root
from atlas_finance.session_continuity import (
    _read_session_ledger,
    _read_shadow_ledger,
    inspect_session_continuity,
)
from atlas_finance.shadow_portfolio import (
    ShadowPortfolioError,
    _validate_forecast,
    load_shadow_portfolio_config,
)
from atlas_finance.storage import Warehouse

ACTIONS = {
    "shadow_policy_violation": (
        "Revisar los pronósticos sellados que incumplen límites de cartera sombra. El owner "
        "puede ponerlos en cuarentena con forward-quarantine; los límites no cambian."
    ),
    "limit_incoherent": (
        "Alinear los topes de estrategia, forward, sombra y control antes de sellar "
        "nuevos pronósticos."
    ),
    "warehouse_unavailable": (
        "Revisar disponibilidad del almacén local; no crear ni reemplazar la base."
    ),
    "ledger_invalid": (
        "Revisar la cadena indicada y conservar sus archivos; no intentar repararla "
        "automáticamente."
    ),
    "calendar_unavailable": (
        "Actualizar y verificar el calendario versionado antes de evaluar este corte."
    ),
    "market_coverage_incomplete": (
        "Capturar precios de las posiciones y fechas indicadas; el histórico no sustituye "
        "sesiones futuras."
    ),
    "continuity_gap": (
        "Revisar faltantes, tardías y exclusiones; conservar los huecos históricos visibles."
    ),
    "paper_conversion_conflict": (
        "Revisar las valuaciones económicas en conflicto sin reemplazar evidencia sellada."
    ),
    "evidence_stale": (
        "Ejecutar un nuevo ciclo paper auditable para reconciliar los ledgers actuales."
    ),
    "evidence_invalid": (
        "Revisar el manifiesto indicado; sus artefactos no pueden respaldar controles."
    ),
    "risk_identity_pending": (
        "Una segunda persona debe inscribir riesgo desde otra cuenta de Windows."
    ),
    "maturity_pending": (
        "Acumular 63 sesiones elegibles por pronóstico, tres pronósticos y 84 días reales."
    ),
    "forward_evaluations_pending": (
        "Completar tres evaluaciones forward sobre pronósticos paper maduros."
    ),
    "human_approvals_pending": (
        "Solicitar revisiones humanas vigentes sobre el fingerprint exacto cuando la "
        "evidencia esté lista."
    ),
    "paper_kill_switch": (
        "El interruptor paper está activado; solo riesgo humano puede liberar según el contrato."
    ),
}


def inspect_phase4(
    runtime_root: Path,
    *,
    as_of: date,
    now: datetime | None = None,
) -> dict[str, Any]:
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise ValueError("phase4 diagnosis requires a timezone-aware observation time")
    root = runtime_root.resolve()
    blockers: list[str] = []
    ledgers: dict[str, dict[str, object]] = {}
    rows: dict[str, list[dict[str, object]]] = {}
    readers = {
        "forward": ("quant_forward_validation.jsonl", read_forward_records, "record_hash"),
        "shadow": ("shadow_portfolio.jsonl", _read_shadow_ledger, "event_hash"),
        "paper": ("paper_sessions.jsonl", _read_session_ledger, "record_hash"),
        "controls": ("control_plane.jsonl", _read_control_ledger, "event_hash"),
        "approvals": ("pilot_approvals.jsonl", _read_approval_ledger, "event_hash"),
    }
    for label, (filename, reader, hash_key) in readers.items():
        try:
            records = reader(root / "state" / filename)
            rows[label] = records
            ledgers[label] = {
                "chain_verified": True,
                "records": len(records),
                "tip": records[-1].get(hash_key) if records else None,
            }
        except (OSError, ValueError, RuntimeError):
            rows[label] = []
            ledgers[label] = {
                "chain_verified": False,
                "records": None,
                "tip": None,
                "error": f"Cadena inválida: state/{filename}",
            }
            blockers.append("ledger_invalid")
    try:
        identity = operator_identity_status(root)
        ledgers["identity"] = {"chain_verified": True, "records": identity["ledger_events"]}
    except (OSError, ValueError, RuntimeError):
        identity = {"status": "invalid", "roles": {}, "roles_ready_for_pilot_review": False}
        ledgers["identity"] = {"chain_verified": False, "records": None}
        blockers.append("ledger_invalid")
    if not identity["roles_ready_for_pilot_review"]:
        blockers.append("risk_identity_pending")
    limits = inspect_limit_coherence(repository_root() / "config")
    if limits["status"] != "coherent":
        blockers.append("limit_incoherent")
    quarantined: dict[str, dict[str, object]] = {}
    closures: dict[str, dict[str, object]] = {}
    try:
        quarantine_events = read_quarantine_ledger(root / "state" / QUARANTINE_LEDGER)
        quarantined = quarantined_forecasts(root, rows["forward"])
        closures = account_closures(rows["shadow"])
        ledgers["quarantine"] = {
            "chain_verified": True,
            "records": len(quarantine_events),
            "tip": quarantine_events[-1].get("event_hash") if quarantine_events else None,
        }
    except (OSError, ValueError, RuntimeError):
        ledgers["quarantine"] = {
            "chain_verified": False,
            "records": None,
            "tip": None,
            "error": f"Cadena inválida: state/{QUARANTINE_LEDGER}",
        }
        blockers.append("ledger_invalid")
    shadow_config = load_shadow_portfolio_config(repository_root() / "config/shadow_portfolio.json")
    rejected_forecasts = []
    for forecast in rows["forward"]:
        if str(forecast["forecast_id"]) in quarantined:
            continue
        try:
            _validate_forecast(forecast, config=shadow_config)
        except ShadowPortfolioError as exc:
            rejected_forecasts.append({"forecast_id": forecast["forecast_id"], "reason": str(exc)})
    if rejected_forecasts:
        blockers.append("shadow_policy_violation")
    excluded = {
        forecast_id
        for forecast_id, closure in closures.items()
        if closure["counts_toward_gate"] is not True
    }
    held_records = [
        record
        for record in rows["forward"]
        if str(record["forecast_id"]) not in quarantined
        and str(record["forecast_id"]) not in closures
    ]
    market = inspect_position_market(root, held_records, as_of=as_of, now=observed_at)
    if market["status"] == "missing":
        blockers.append("warehouse_unavailable")
    elif market["status"] == "calendar_unavailable":
        blockers.append("calendar_unavailable")
    elif market["status"] != "complete":
        blockers.append("market_coverage_incomplete")
    continuity: dict[str, object] = {"blocking_checks_passed": False, "status": "unavailable"}
    forecasts: list[dict[str, object]] = []
    if market["status"] not in {"missing", "calendar_unavailable"} and all(
        ledgers[k]["chain_verified"] for k in ("forward", "shadow", "paper")
    ):
        try:
            continuity, forecasts = inspect_session_continuity(
                root,
                config_path=repository_root() / "config/session_continuity.json",
                as_of=as_of,
                now=observed_at,
            )
        except (OSError, ValueError, RuntimeError, duckdb.Error):
            continuity["error"] = (
                "La continuidad no puede verificarse con los datos y calendario actuales."
            )
        if continuity["blocking_checks_passed"] is not True:
            blockers.append("continuity_gap")
    recaptures = _recapture_audit(rows["shadow"])
    try:
        _session_candidates(
            rows["shadow"],
            forecast_by_id={str(r["forecast_id"]): r for r in rows["forward"]},
            config=load_paper_session_config(repository_root() / "config/paper_sessions.json"),
            now=observed_at,
        )
    except (OSError, ValueError, RuntimeError):
        blockers.append("paper_conversion_conflict")
    artifacts = inspect_operational_artifacts(
        root,
        ledgers,
        as_of=as_of,
        market=market,
        continuity=continuity,
    )
    if any(a["status"] == "invalid" for a in artifacts):
        blockers.append("evidence_invalid")
    if any(a["current"] is not True for a in artifacts):
        blockers.append("evidence_stale")
    if rows["controls"] and rows["controls"][-1].get("paper_kill_switch_engaged") is True:
        blockers.append("paper_kill_switch")
    policy = load_promotion_config(repository_root() / "config/pilot_promotion.json")
    counted_forecasts = [f for f in forecasts if str(f["forecast_id"]) not in excluded]
    counts = {str(f["forecast_id"]): len(f["captured_dates"]) for f in counted_forecasts}
    mature = {
        fid
        for fid, count in counts.items()
        if count >= policy.minimum_eligible_sessions_per_forecast
    }
    captured = sorted({d for f in counted_forecasts for d in f["captured_dates"]})
    span = (
        (date.fromisoformat(captured[-1]) - date.fromisoformat(captured[0])).days if captured else 0
    )
    if (
        len(mature) < policy.minimum_mature_forecasts
        or span < policy.minimum_observation_span_calendar_days
    ):
        blockers.append("maturity_pending")
    evaluations = 0
    quant_parent = root / "artifacts/quant"
    quant_dirs = (
        sorted((p for p in quant_parent.iterdir() if p.is_dir()), reverse=True)
        if quant_parent.is_dir()
        else []
    )
    if quant_dirs:
        try:
            evaluations = sum(
                r.get("status") == "complete"
                and r.get("forecast_id") in mature
                and int(r.get("horizon_sessions", 0)) >= policy.minimum_forward_horizon_sessions
                for r in _read_verified_csv(quant_dirs[0], "forward_evaluations.csv")
            )
        except (OSError, ValueError, RuntimeError, KeyError):
            blockers.append("evidence_invalid")
    if evaluations < policy.minimum_complete_forward_evaluations:
        blockers.append("forward_evaluations_pending")
    promotion = next(a for a in artifacts if a["component"] == "promotion_gate")
    approvals = {}
    if promotion["current"] and promotion.get("evidence_fingerprint"):
        approvals = _effective_approvals(
            rows["approvals"],
            evidence_fingerprint=str(promotion["evidence_fingerprint"]),
            required_roles=policy.required_approval_roles,
            observed_at=observed_at,
            validity_days=policy.approval_validity_calendar_days,
        )
    if set(approvals) != set(policy.required_approval_roles):
        blockers.append("human_approvals_pending")
    blockers = sorted(set(blockers))
    quarantined_rows = quarantine_summary(quarantined)
    closed_rows = [closures[key] for key in sorted(closures)]
    fingerprint_payload = {
        "as_of": as_of.isoformat(),
        "ledgers": ledgers,
        "market": market,
        "forecasts": forecasts,
        "rejected_forecasts": rejected_forecasts,
        "quarantined_forecasts": quarantined_rows,
        "closed_accounts": closed_rows,
        "limit_coherence": limits,
        "identity": identity,
        "calendar": CALENDAR_VERSION,
    }
    fingerprint = hashlib.sha256(
        json.dumps(
            fingerprint_payload,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()
    return {
        "schema_version": 1,
        "status": "blocked" if blockers else "diagnostic_complete",
        "as_of": as_of.isoformat(),
        "observed_at": observed_at.isoformat(),
        "calendar_version": CALENDAR_VERSION,
        "read_only": True,
        "ledgers": ledgers,
        "operator_identity": identity,
        "market": market,
        "continuity": continuity,
        "forecasts": forecasts,
        "rejected_forecasts": rejected_forecasts,
        "quarantined_forecasts": quarantined_rows,
        "closed_accounts": closed_rows,
        "limit_coherence": limits,
        "recaptures": recaptures,
        "operational_artifacts": artifacts,
        "blockers": blockers,
        "maturity": {
            "eligible_by_forecast": counts,
            "mature_forecasts": len(mature),
            "minimum_sessions_per_forecast": policy.minimum_eligible_sessions_per_forecast,
            "observation_span_calendar_days": span,
            "complete_forward_evaluations": evaluations,
        },
        "actions": [{"code": code, "message": ACTIONS[code]} for code in blockers],
        "evidence_fingerprint": fingerprint,
        "pilot_authorized": False,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
        "broker_connected": False,
        "orders_sent": 0,
    }


def inspect_position_market(
    root: Path,
    forecasts: list[dict[str, object]],
    *,
    as_of: date,
    now: datetime,
) -> dict[str, Any]:
    warehouse_path = root / "data/atlas.duckdb"
    if not warehouse_path.is_file():
        return {"status": "missing", "positions": [], "required_market_date": None}
    try:
        due = due_market_dates(after=date(as_of.year, 1, 1), as_of=as_of, now=now)
    except MarketCalendarError:
        return {"status": "calendar_unavailable", "positions": [], "required_market_date": None}
    required = due[-1] if due else None
    previous = due[-2] if len(due) > 1 else None
    symbols = sorted({str(h["symbol"]) for f in forecasts for h in f.get("holdings", [])})
    positions = []
    warehouse = Warehouse(warehouse_path, read_only=True, observed_before=now)
    try:
        with warehouse.connect() as connection:
            global_latest = connection.execute(
                "SELECT max(date) FROM market_prices_eod WHERE date <= ? AND observed_at <= ?",
                [as_of, now.astimezone(UTC).replace(tzinfo=None)],
            ).fetchone()[0]
        for symbol in symbols:
            prices = warehouse.load_market_prices(symbol, as_of=as_of.isoformat()).to_dicts()
            available = {row["date"]: row for row in prices}
            needed = [d for d in (previous, required) if d is not None]
            missing = [
                d.isoformat()
                for d in needed
                if d not in available
                or not (
                    math.isfinite(float(available[d]["close"])) and float(available[d]["close"]) > 0
                )
            ]
            positions.append(
                {
                    "symbol": symbol,
                    "latest_date": max(available).isoformat() if available else None,
                    "missing_return_dates": missing,
                    "return_available": not missing,
                    "source_hashes": [
                        str(available[d]["source_hash"]) for d in needed if d in available
                    ],
                }
            )
        return {
            "status": "complete" if all(r["return_available"] for r in positions) else "incomplete",
            "required_market_date": required.isoformat() if required else None,
            "global_latest_date": global_latest.isoformat() if global_latest else None,
            "positions": positions,
        }
    except (duckdb.Error, OSError, ValueError):
        return {
            "status": "unavailable",
            "positions": [],
            "required_market_date": None,
            "error": "No se pudo consultar el mercado local; revisar esquema y acceso de lectura.",
        }


def inspect_operational_artifacts(
    root: Path,
    ledgers: dict[str, dict[str, object]],
    *,
    as_of: date,
    market: dict[str, Any],
    continuity: dict[str, object],
) -> list[dict[str, object]]:
    result = []
    for family in ("session_continuity", "paper_reconciliation", "control_plane", "promotion_gate"):
        parent = root / "artifacts" / family
        directories = (
            sorted((p for p in parent.iterdir() if p.is_dir()), reverse=True)
            if parent.is_dir()
            else []
        )
        row: dict[str, object] = {"component": family, "status": "missing", "current": False}
        if directories:
            directory = directories[0]
            row["run_id"] = directory.name
            try:
                manifest = json.loads((directory / "manifest.json").read_text("utf-8"))
                hashes = manifest["artifact_sha256"]
                if "summary.json" not in hashes:
                    raise ValueError("summary is not sealed")
                for filename, sha in hashes.items():
                    if Path(filename).name != filename or filename in {".", ".."}:
                        raise ValueError("invalid manifest filename")
                    if hashlib.sha256((directory / filename).read_bytes()).hexdigest() != sha:
                        raise ValueError("artifact hash mismatch")
                summary = json.loads((directory / "summary.json").read_text("utf-8"))
                current = (
                    summary.get("as_of", summary.get("source_shadow_as_of")) == as_of.isoformat()
                )
                if family == "session_continuity":
                    current = (
                        current and summary.get("shadow_ledger_tip") == ledgers["shadow"]["tip"]
                    )
                    current = (
                        current and summary.get("session_ledger_tip") == ledgers["paper"]["tip"]
                    )
                    current = (
                        current
                        and bool(summary.get("market_fingerprint"))
                        and (
                            summary.get("market_fingerprint")
                            == continuity.get("market_fingerprint")
                        )
                    )
                elif family == "paper_reconciliation":
                    # A matching ledger tip alone cannot certify a revised warehouse snapshot.
                    current = current and bool(continuity.get("market_fingerprint"))
                    current = (
                        current and summary.get("shadow_event_tip") == ledgers["shadow"]["tip"]
                    )
                else:
                    current = (
                        current and summary.get("shadow_event_tip") == ledgers["shadow"]["tip"]
                    )
                    current = (
                        current and summary.get("session_ledger_tip") == ledgers["paper"]["tip"]
                    )
                    dependencies = {str(r["component"]): r for r in result}
                    current = current and all(r["current"] for r in result)
                    current = current and summary.get("source_continuity_run_id") == dependencies[
                        "session_continuity"
                    ].get("run_id")
                    current = current and summary.get(
                        "source_reconciliation_run_id"
                    ) == dependencies["paper_reconciliation"].get("run_id")
                    if family == "control_plane":
                        current = (
                            current
                            and summary.get("control_events") == ledgers["controls"]["records"]
                        )
                        current = current and summary.get("market_data") == market
                        current = current and summary.get("market_fingerprint") == continuity.get(
                            "market_fingerprint"
                        )
                        current = (
                            current
                            and summary.get("operator_identity", {}).get("ledger_events")
                            == ledgers["identity"]["records"]
                        )
                    else:
                        current = current and summary.get("source_control_run_id") == dependencies[
                            "control_plane"
                        ].get("run_id")
                        current = (
                            current
                            and summary.get("operator_identity_events")
                            == ledgers["identity"]["records"]
                        )
                        row["evidence_fingerprint"] = summary.get("evidence_fingerprint")
                row.update(status="verified", current=current)
            except (OSError, ValueError, KeyError, TypeError):
                row.update(status="invalid", current=False)
        result.append(row)
    return result
