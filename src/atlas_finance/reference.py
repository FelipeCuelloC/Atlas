"""Prospective paired comparison, isolated from promotion evidence and old forecasts."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from atlas_finance.ledger_io import append_chained_records
from atlas_finance.market_calendar import due_market_dates

POLICY = "paired_equal_weight_prospective_no_promotion_v1"
SAFE = {"recommendation": None, "investment_ready": False, "live_trading": False}


class ReferenceError(RuntimeError):
    """Preserve existing evidence and explain why comparison cannot proceed."""


def path(root: Path) -> Path:
    return root / "state" / "equal_weight_reference.jsonl"


def digest(payload: dict[str, Any]) -> str:
    body = {k: v for k, v in payload.items() if k != "record_hash"}
    return hashlib.sha256(
        json.dumps(
            body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()
    ).hexdigest()


def read(root: Path) -> list[dict[str, Any]]:
    target = path(root)
    if not target.is_file():
        return []
    rows = []
    tip = None
    try:
        for line in target.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if (
                row["sequence"] != len(rows) + 1
                or row["previous_record_hash"] != tip
                or row["record_hash"] != digest(row)
                or row["policy"] != POLICY
                or any(row.get(k) != v for k, v in SAFE.items())
            ):
                raise ReferenceError(
                    "Cadena de referencia inválida; conservar y revisar el ledger."
                )
            rows.append(row)
            tip = row["record_hash"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ReferenceError(f"Ledger de referencia ilegible: {exc}") from exc
    return rows


def _append(root: Path, body: dict[str, Any], *, now: datetime) -> dict[str, Any]:
    previous = read(root)
    row = {
        **body,
        **SAFE,
        "policy": POLICY,
        "sequence": len(previous) + 1,
        "recorded_at": now.isoformat(),
        "previous_record_hash": previous[-1]["record_hash"] if previous else None,
    }
    row["record_hash"] = digest(row)
    append_chained_records(
        path(root),
        previous=previous,
        appended=[row],
        reader=lambda _: read(root),
        hash_key="record_hash",
        error_type=ReferenceError,
    )
    return row


def seal(
    root: Path, source: dict[str, Any], symbols: list[str], *, now: datetime, source_hash: str
) -> dict[str, Any]:
    if now.tzinfo is None:
        raise ReferenceError("El sello requiere hora UTC verificable.")
    now = now.astimezone(UTC)
    names = sorted(set(symbols))
    if len(names) < 3 or len(names) != len(symbols) or len(source_hash) != 64:
        raise ReferenceError("Se requieren tres activos únicos y hash completo del insumo.")
    primary = {p["symbol"]: float(p["target_weight"]) for p in source["holdings"]}
    cost = float(source["entry_cost_bps"])
    decision = str(source["source_decision_date"])
    if (
        date.fromisoformat(decision) > now.date()
        or not set(primary) <= set(names)
        or abs(sum(primary.values()) - 1) > 1e-9
        or any(not math.isfinite(w) or not 0 < w <= 0.4 for w in primary.values())
        or not math.isfinite(cost)
        or not 0 <= cost <= 100
    ):
        raise ReferenceError("Pesos, costos o fecha del pronóstico no son admisibles.")
    economics = {
        "source_forecast_id": source["forecast_id"],
        "decision_date": decision,
        "primary_weights": primary,
        "equal_weights": dict.fromkeys(names, 1 / len(names)),
        "entry_cost_bps": cost,
    }
    for old in read(root):
        if old["kind"] == "seal" and old["decision_date"] == decision:
            if any(old[k] != v for k, v in economics.items()):
                raise ReferenceError("La decisión ya está sellada con otros pesos; no reemplazar.")
            return old
    return _append(
        root,
        {
            **economics,
            "kind": "seal",
            "sealed_at": now.isoformat(),
            "pair_id": digest(economics),
            "source_hash": source_hash,
            "horizons_sessions": [21, 63, 126],
            "valuation_method": "buy_hold_daily_vintage_returns_entry_at_next_close",
            "counts_for_promotion": False,
        },
        now=now,
    )


def _due(pair: dict[str, Any], now: datetime) -> list[date]:
    return due_market_dates(
        after=datetime.fromisoformat(pair["sealed_at"]).date(),
        as_of=now.astimezone(UTC).date(),
        now=now,
    )[: max(pair["horizons_sessions"]) + 1]


def capture(
    root: Path,
    pair: dict[str, Any],
    session: date,
    returns: dict[str, float],
    *,
    now: datetime,
    sources: dict[str, Any],
) -> dict[str, Any]:
    records = read(root)
    values = [r for r in records if r["kind"] == "valuation" and r["pair_id"] == pair["pair_id"]]
    due = _due(pair, now)
    if not due or session != due[-1] or now.astimezone(UTC).date() > session + timedelta(days=1):
        raise ReferenceError(
            "Captura tardía o sesión no cerrada: no fabricar evidencia prospectiva."
        )
    if set(returns) != set(pair["equal_weights"]) or any(
        not math.isfinite(v) or v <= -1 for v in returns.values()
    ):
        raise ReferenceError(
            "Cobertura incompleta o retorno inválido; completar datos antes de capturar."
        )
    existing = next((r for r in values if r["session"] == session.isoformat()), None)
    if existing:
        if existing["asset_returns"] != returns:
            raise ReferenceError("Recaptura con retornos distintos; conservar la primera captura.")
        return existing
    captured = {date.fromisoformat(r["session"]) for r in values}
    if [d for d in due if d not in captured] != [session]:
        raise ReferenceError("Hueco de continuidad; requiere revisión humana, no backfill.")
    if values:
        growth = {s: values[-1]["asset_growth"][s] * (1 + returns[s]) for s in returns}
    else:
        growth = dict.fromkeys(returns, 1 - pair["entry_cost_bps"] / 10000)
    totals = {
        label: sum(w * growth[s] for s, w in pair[f"{label}_weights"].items()) - 1
        for label in ("primary", "equal")
    }
    return _append(
        root,
        {
            "kind": "valuation",
            "pair_id": pair["pair_id"],
            "session": session.isoformat(),
            "asset_returns": returns,
            "asset_growth": growth,
            "source_evidence": sources,
            "primary_return": totals["primary"],
            "equal_return": totals["equal"],
            "excess_return": totals["primary"] - totals["equal"],
        },
        now=now,
    )


def status(root: Path, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    rows = read(root)
    pairs = []
    for pair in [r for r in rows if r["kind"] == "seal"]:
        values = [r for r in rows if r["kind"] == "valuation" and r["pair_id"] == pair["pair_id"]]
        missing = [
            d.isoformat()
            for d in _due(pair, now)
            if d.isoformat() not in {v["session"] for v in values}
        ]
        last = values[-1] if values else {}
        pairs.append(
            {
                **pair,
                "eligible_sessions": max(0, len(values) - 1),
                "entry_captured": bool(values),
                "missing_sessions": missing,
                "status": "continuity_gap" if missing else "tracking",
                **{k: last.get(k) for k in ("primary_return", "equal_return", "excess_return")},
            }
        )
    return {
        "schema_version": 1,
        "chain_verified": True,
        "records": len(rows),
        "pairs": pairs,
        "chain_tip": rows[-1]["record_hash"] if rows else None,
        **SAFE,
        "counts_for_promotion": False,
    }


def run(root: Path, *, now: datetime | None = None) -> dict[str, Any]:
    """Use verified local quant artifacts; never write the warehouse or original ledgers."""
    import polars as pl

    from atlas_finance.quant.forward_validation import read_forward_records

    now = now or datetime.now(UTC)
    directories = sorted((root / "artifacts" / "quant").glob("quant-*"), reverse=True)
    if not directories:
        raise ReferenceError("No hay corrida quant; ejecutar Correr quant primero.")
    directory = directories[0]
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    for name in ("forward_record.json", "decisions.csv", "summary.json"):
        expected = manifest["artifact_sha256"].get(name)
        if not expected or hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ReferenceError(f"Artefacto quant alterado o sin hash: {name}.")
    source = json.loads((directory / "forward_record.json").read_text(encoding="utf-8"))
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    closed = due_market_dates(
        after=max(date(now.year, 1, 1), now.date() - timedelta(days=7)), as_of=now.date(), now=now
    )
    if closed and summary.get("data_end") != closed[-1].isoformat():
        raise ReferenceError(
            "Corrida quant obsoleta; actualizar precios y Correr quant antes del sello."
        )
    if datetime.fromisoformat(str(source.get("issued_at"))) > now:
        raise ReferenceError("El pronóstico de origen fue emitido después del corte solicitado.")
    originals = read_forward_records(root / "state" / "quant_forward_validation.jsonl")
    if source not in originals:
        raise ReferenceError("La corrida no contiene un pronóstico sellado vigente.")
    decisions = pl.read_csv(directory / "decisions.csv", try_parse_dates=True)
    names = decisions.filter(
        pl.col("decision_date") == date.fromisoformat(str(source["source_decision_date"]))
    )["symbol"].to_list()
    seal(
        root,
        source,
        names,
        now=now,
        source_hash=hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest(),
    )
    errors = capture_all(root, now=now)
    return {**status(root, now=now), "capture_errors": errors}


def _returns_for_day(
    root: Path, pair: dict[str, Any], day: date, now: datetime
) -> tuple[dict[str, float], dict[str, Any]]:
    from atlas_finance.storage import Warehouse

    warehouse = Warehouse(root / "data" / "atlas.duckdb", read_only=True, observed_before=now)
    asset_returns = {}
    evidence = {}
    due = _due(pair, now)
    for symbol in pair["equal_weights"]:
        prices = warehouse.load_market_prices(symbol, as_of=day.isoformat()).sort("date")
        if prices.is_empty() or prices["date"][-1] != day or prices.height < 2:
            raise ReferenceError(f"Falta precio de {symbol} en {day}; no capturar retorno cero.")
        prev = due[-2] if len(due) > 1 else None
        if prev is not None and prices["date"][-2] != prev:
            raise ReferenceError(f"Falta precio anterior de {symbol}; revisar cobertura.")
        latest = prices["adjusted_close"][-1]
        previous = prices["adjusted_close"][-2]
        if (
            latest is None
            or previous is None
            or not math.isfinite(latest)
            or not math.isfinite(previous)
            or min(latest, previous) <= 0
        ):
            raise ReferenceError(
                f"Precios ajustados inválidos para {symbol}; revisar el proveedor."
            )
        sample = prices.tail(2).select("date", "adjusted_close", "source_hash", "observed_at")
        asset_returns[symbol] = float(latest / previous - 1)
        evidence[symbol] = {
            "snapshot_sha256": hashlib.sha256(sample.write_csv().encode()).hexdigest(),
            "observations": json.loads(sample.write_json()),
        }
    return asset_returns, evidence


def capture_all(root: Path, *, now: datetime) -> list[dict[str, str]]:
    errors = []
    for pair in [r for r in read(root) if r["kind"] == "seal"]:
        values = [
            r for r in read(root) if r["kind"] == "valuation" and r["pair_id"] == pair["pair_id"]
        ]
        if len(values) >= max(pair["horizons_sessions"]) + 1:
            continue
        due = _due(pair, now)
        if not due or (values and values[-1]["session"] == due[-1].isoformat()):
            continue
        try:
            returns, evidence = _returns_for_day(root, pair, due[-1], now)
            capture(root, pair, due[-1], returns, now=now, sources=evidence)
        except ReferenceError as exc:
            errors.append({"pair_id": pair["pair_id"], "error": str(exc)})
    return errors
