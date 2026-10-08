"""Human forecasts about the TES curve, issued, resolved and scored in a hash-chained ledger.

Atlas never invents a probability: ``add_forecast`` records what a person typed. A forecast
is resolved only after its date has passed and only with data dated on or before
``resolves_on``; if that data is not in the store/analytics yet it stays pending. The ledger
``fixed-income/ledgers/forecasts.jsonl`` holds three kinds of record: ``issue``, ``resolve``
and ``void``. Scoring is the multi-class Brier score (0 best, 2 worst) and a clipped log
loss, compared with the uniform-probability baseline.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.bizdays import is_business_day, load_closures
from atlas_finance.fixed_income.catalog.chain import (
    ForecastLedgerError,
    append_record,
    forecast_ledger_path,
    hash_of,
    read_forecast_ledger,
)
from atlas_finance.fixed_income.catalog.source import Analytics, load_analytics
from atlas_finance.fixed_income.store import BOGOTA, FixedIncomeStore
from atlas_finance.project_focus import DISCLAIMER

POLICY = "tes_human_forecasts_no_invented_probabilities_no_orders_v1"
STORE_SERIES = (
    "tes_cop_1y",
    "tes_cop_5y",
    "tes_cop_10y",
    "tes_uvr_1y",
    "tes_uvr_5y",
    "tes_uvr_10y",
    "policy_rate",
    "ipc_index",
)
BINARY_OPS = (">", ">=", "<", "<=")
DATE_RULES = ("on_or_before", "last_on_or_before")
LOG_LOSS_CLIP = 1e-6
CALIBRATION_MIN = 20
SUM_TOLERANCE = 1e-9


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise FixedIncomeError(f"{name} debe ser un numero finito")
    return float(value)


def _local_date(now: datetime | None) -> tuple[datetime, date]:
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment, moment.astimezone(BOGOTA).date()


def _iso(value: date | str, name: str) -> str:
    try:
        return (value if isinstance(value, date) else date.fromisoformat(str(value))).isoformat()
    except ValueError as exc:
        raise FixedIncomeError(f"{name} debe ser una fecha ISO (AAAA-MM-DD)") from exc


def _allowed_series(analytics: Analytics | None) -> set[str]:
    allowed = set(STORE_SERIES)
    if analytics is not None:
        allowed |= set(analytics.timeseries.get("series", {}))
    return allowed


def _clean_rule(rule: dict, outcomes: list[str], allowed: set[str]) -> dict:
    if not isinstance(rule, dict):
        raise FixedIncomeError("rule debe ser un objeto")
    series, op = rule.get("series"), rule.get("op")
    date_rule = rule.get("date_rule", "last_on_or_before")
    if series not in allowed:
        raise FixedIncomeError(f"Serie desconocida para la regla: {series!r}")
    if date_rule not in DATE_RULES:
        raise FixedIncomeError(f"date_rule debe ser uno de {DATE_RULES}")
    if op in BINARY_OPS:
        if len(outcomes) != 2:
            raise FixedIncomeError("Los operadores > >= < <= solo sirven para pronosticos binarios")
        return {
            "series": series,
            "op": op,
            "threshold": _number(rule.get("threshold"), "threshold"),
            "date_rule": date_rule,
        }
    if op == "between-buckets":
        thresholds = rule.get("thresholds")
        if not isinstance(thresholds, list) or len(thresholds) != len(outcomes) - 1:
            raise FixedIncomeError("between-buckets requiere len(outcomes) - 1 umbrales")
        values = [_number(t, "thresholds") for t in thresholds]
        if any(b <= a for a, b in zip(values, values[1:], strict=False)):
            raise FixedIncomeError("Los umbrales deben ser estrictamente crecientes")
        if date_rule != "last_on_or_before":
            raise FixedIncomeError("between-buckets solo admite date_rule last_on_or_before")
        return {"series": series, "op": op, "thresholds": values, "date_rule": date_rule}
    raise FixedIncomeError(f"Operador no soportado: {op!r}")


def add_forecast(
    runtime: Path,
    *,
    question: str,
    outcomes: list[str],
    probabilities: list[float],
    resolves_on: date | str,
    rule: dict,
    now: datetime | None = None,
) -> dict:
    """Record a human forecast. Binary: ``outcomes[0]`` happens when the rule's condition holds."""
    runtime = Path(runtime)
    moment, today = _local_date(now)
    text = str(question or "").strip()
    if not text:
        raise FixedIncomeError("La pregunta no puede estar vacia")
    labels = [str(o).strip() for o in outcomes or []]
    if len(labels) < 2 or len(set(labels)) != len(labels) or not all(labels):
        raise FixedIncomeError("Se requieren al menos dos resultados distintos y no vacios")
    probs = [_number(p, "probabilidad") for p in probabilities or []]
    if len(probs) != len(labels):
        raise FixedIncomeError("Debe haber una probabilidad por resultado")
    if any(p < 0 or p > 1 for p in probs) or abs(sum(probs) - 1.0) > SUM_TOLERANCE:
        raise FixedIncomeError("Las probabilidades deben estar en [0, 1] y sumar 1")
    due = _iso(resolves_on, "resolves_on")
    if date.fromisoformat(due) <= today:
        raise FixedIncomeError("resolves_on debe ser posterior a la fecha de emision")
    analytics = load_analytics(runtime)
    if analytics is None:
        raise FixedIncomeError("Sin analisis TES sellado: no se puede fijar data_cutoff")
    clean = _clean_rule(rule, labels, _allowed_series(analytics))
    issued_at = moment.isoformat()
    body = {
        "kind": "issue",
        "question": text,
        "outcomes": labels,
        "probabilities": probs,
        "resolves_on": due,
        "rule": clean,
        "issued_at": issued_at,
        "data_cutoff": analytics.as_of,
        "analytics_build_id": analytics.build_id,
        "human_entered_probabilities": True,
    }
    forecast_id = hash_of(body)[:16]
    path = forecast_ledger_path(runtime)
    if any(r.get("forecast_id") == forecast_id for r in read_forecast_ledger(path)):
        raise FixedIncomeError("Pronostico duplicado")
    return append_record(
        path,
        {**body, "forecast_id": forecast_id},
        reader=read_forecast_ledger,
        error=ForecastLedgerError,
        policy=POLICY,
        now=moment,
    )


def void_forecast(
    runtime: Path, forecast_id: str, reason: str, *, now: datetime | None = None
) -> dict:
    runtime = Path(runtime)
    moment, _ = _local_date(now)
    path = forecast_ledger_path(runtime)
    state = _fold(read_forecast_ledger(path)).get(forecast_id)
    if state is None:
        raise FixedIncomeError(f"Pronostico desconocido: {forecast_id}")
    if state["status"] != "issued":
        raise FixedIncomeError("Solo se anula un pronostico pendiente")
    if not str(reason or "").strip():
        raise FixedIncomeError("Se requiere un motivo")
    return append_record(
        path,
        {"kind": "void", "forecast_id": forecast_id, "reason": str(reason).strip()},
        reader=read_forecast_ledger,
        error=ForecastLedgerError,
        policy=POLICY,
        now=moment,
    )


# ---------------------------------------------------------------------------- resolution


def _fold(records: list[dict]) -> dict[str, dict]:
    states: dict[str, dict] = {}
    for record in records:
        kind, fid = record.get("kind"), record.get("forecast_id")
        if kind == "issue":
            if fid in states:
                raise ForecastLedgerError("pronosticos: emision repetida")
            states[fid] = {**record, "status": "issued", "outcome": None, "evidence": None}
        elif kind in ("resolve", "void"):
            state = states.get(fid)
            if state is None or state["status"] != "issued":
                raise ForecastLedgerError("pronosticos: cierre sin emision pendiente")
            if kind == "resolve":
                state.update(
                    status="resolved",
                    outcome=record["outcome"],
                    evidence=record["evidence"],
                    resolved_at=record["recorded_at"],
                )
            else:
                state.update(status="void", void_reason=record["reason"])
        else:
            raise ForecastLedgerError(f"pronosticos: tipo de registro desconocido {kind!r}")
    return states


def _last_business_day(day: date) -> date:
    try:
        closures = load_closures()
    except FixedIncomeError:
        closures = frozenset()
    while not is_business_day(day, closures):
        day -= timedelta(days=1)
    return day


def _points(runtime: Path, analytics: Analytics, series: str) -> tuple[list[dict], str]:
    """Dated values (percent/bp units of the series) and where they come from."""
    ts = analytics.timeseries
    if series in ts.get("series", {}):
        return (
            [
                {"date": d, "value": v}
                for d, v in zip(ts["dates"], ts["series"][series], strict=True)
                if v is not None
            ],
            "analytics",
        )
    rows = FixedIncomeStore(runtime).observations()
    return (
        [
            {"date": r["observed_on"], "value": float(r["value"]), "raw_sha256": r["raw_sha256"]}
            for r in rows
            if r["series"] == series
        ],
        "store",
    )


def _bucket(thresholds: list[float], value: float) -> int:
    return sum(value >= t for t in thresholds)


def _holds(op: str, value: float, threshold: float) -> bool:
    return {
        ">": value > threshold,
        ">=": value >= threshold,
        "<": value < threshold,
        "<=": value <= threshold,
    }[op]


def _decide(state: dict, points: list[dict], source: str, analytics: Analytics) -> tuple:
    """(evidence, outcome index) or (None, reason) when the data is not there yet."""
    rule, due = state["rule"], state["resolves_on"]
    window = [p for p in points if p["date"] <= due]
    needed = _last_business_day(date.fromisoformat(due)).isoformat()
    if not window or window[-1]["date"] < needed:
        have = window[-1]["date"] if window else None
        return None, f"datos hasta {have}; se necesita {needed}"
    last = window[-1]
    evidence = {
        "series": rule["series"],
        "source": source,
        "date_rule": rule["date_rule"],
        "resolves_on": due,
        "analytics_build_id": analytics.build_id,
        "analytics_as_of": analytics.as_of,
    }
    if rule["op"] == "between-buckets":
        idx = _bucket(rule["thresholds"], last["value"])
        point = last
    elif rule["date_rule"] == "last_on_or_before":
        idx = 0 if _holds(rule["op"], last["value"], rule["threshold"]) else 1
        point = last
    else:  # on_or_before: did the condition hold on any date in (data_cutoff, resolves_on]?
        seen = [p for p in window if p["date"] > state["data_cutoff"]]
        if not seen:
            return None, f"sin datos posteriores al corte {state['data_cutoff']}"
        hits = [p for p in seen if _holds(rule["op"], p["value"], rule["threshold"])]
        idx = 0 if hits else 1
        point = hits[0] if hits else last
        evidence["window_observations"] = len(seen)
    evidence.update(value=point["value"], observed_on=point["date"])
    if "raw_sha256" in point:
        evidence["raw_sha256"] = point["raw_sha256"]
    return evidence, idx


def resolve_due(runtime: Path, now: datetime | None = None) -> dict:
    """Resolve every issued forecast whose date has passed and whose data is available."""
    runtime = Path(runtime)
    moment, today = _local_date(now)
    path = forecast_ledger_path(runtime)
    states = _fold(read_forecast_ledger(path))
    resolved, pending = [], []
    analytics = None
    loaded = False
    for fid, state in states.items():
        if state["status"] != "issued":
            continue
        if date.fromisoformat(state["resolves_on"]) >= today:
            pending.append({"forecast_id": fid, "reason": "fecha de resolucion no ha pasado"})
            continue
        if not loaded:
            analytics, loaded = load_analytics(runtime), True
        if analytics is None:
            pending.append({"forecast_id": fid, "reason": "sin analisis TES sellado"})
            continue
        points, source = _points(runtime, analytics, state["rule"]["series"])
        evidence, idx = _decide(state, points, source, analytics)
        if evidence is None:
            pending.append({"forecast_id": fid, "reason": idx})
            continue
        append_record(
            path,
            {
                "kind": "resolve",
                "forecast_id": fid,
                "outcome": state["outcomes"][idx],
                "outcome_index": idx,
                "evidence": evidence,
            },
            reader=read_forecast_ledger,
            error=ForecastLedgerError,
            policy=POLICY,
            now=moment,
        )
        resolved.append(fid)
    return {"resolved": resolved, "pending": pending, "checked": len(states)}


# ---------------------------------------------------------------------------- scoring


def brier(probabilities: list[float], outcome_index: int) -> float:
    """Multi-class Brier score: sum over outcomes of (p - 1[outcome])^2, in [0, 2]."""
    return sum((p - (1.0 if k == outcome_index else 0.0)) ** 2 for k, p in enumerate(probabilities))


def log_loss(probabilities: list[float], outcome_index: int) -> float:
    return -math.log(min(1.0, max(LOG_LOSS_CLIP, probabilities[outcome_index])))


def uniform_brier(n_outcomes: int) -> float:
    return (n_outcomes - 1) / n_outcomes


def _calibration(rows: list[tuple[list[float], int]]) -> list[dict]:
    bins = [[0.0, 0.0, 0] for _ in range(5)]
    for probs, idx in rows:
        for k, p in enumerate(probs):
            cell = bins[min(4, int(p * 5))]
            cell[0] += p
            cell[1] += 1.0 if k == idx else 0.0
            cell[2] += 1
    return [
        {
            "bin": f"{i / 5:.1f}-{(i + 1) / 5:.1f}",
            "n": n,
            "mean_probability": round(sp / n, 6),
            "observed_frequency": round(so / n, 6),
        }
        for i, (sp, so, n) in enumerate(bins)
        if n
    ]


def forecasts_payload(runtime: Path) -> dict:
    states = _fold(read_forecast_ledger(forecast_ledger_path(Path(runtime))))
    rows, scored = [], []
    for fid, s in states.items():
        row: dict[str, Any] = {
            "forecast_id": fid,
            "question": s["question"],
            "outcomes": s["outcomes"],
            "probabilities": s["probabilities"],
            "resolves_on": s["resolves_on"],
            "rule": s["rule"],
            "issued_at": s["issued_at"],
            "data_cutoff": s["data_cutoff"],
            "status": s["status"],
            "outcome": s["outcome"],
            "evidence": s["evidence"],
            "brier": None,
            "log_loss": None,
        }
        if s["status"] == "void":
            row["void_reason"] = s["void_reason"]
        if s["status"] == "resolved":
            idx = s["outcomes"].index(s["outcome"])
            row["brier"] = round(brier(s["probabilities"], idx), 10)
            row["log_loss"] = round(log_loss(s["probabilities"], idx), 10)
            scored.append((s["probabilities"], idx))
        rows.append(row)
    n = len(scored)
    scoring: dict[str, Any] = {
        "n_resolved": n,
        "n_issued_pending": sum(1 for s in states.values() if s["status"] == "issued"),
        "n_void": sum(1 for s in states.values() if s["status"] == "void"),
        "brier_definition": "suma sobre resultados de (p - 1[ocurrio])^2; rango 0 (perfecto) a 2",
        "mean_brier": round(sum(brier(p, i) for p, i in scored) / n, 10) if n else None,
        "mean_log_loss": round(sum(log_loss(p, i) for p, i in scored) / n, 10) if n else None,
        "log_loss_clip": LOG_LOSS_CLIP,
        "baseline_uniform_brier": (
            round(sum(uniform_brier(len(p)) for p, _ in scored) / n, 10) if n else None
        ),
        "calibration": _calibration(scored) if n >= CALIBRATION_MIN else None,
    }
    if n < CALIBRATION_MIN:
        scoring["calibration_reason"] = (
            f"Se requieren al menos {CALIBRATION_MIN} pronosticos resueltos; hay {n}"
        )
    return {
        "schema": "tes.forecasts.v1",
        "forecasts": rows,
        "scoring": scoring,
        "human_entered_probabilities": True,
        "disclaimer": DISCLAIMER,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
