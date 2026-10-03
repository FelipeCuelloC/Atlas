"""Live watchlist monitor: what each price did and what needs attention right now."""

from __future__ import annotations

import json
import math
import statistics
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from atlas_finance.market_calendar import MarketCalendarError, due_market_dates

HISTORY_CALENDAR_DAYS = 420
SPARK_POINTS = 60
RETURN_WINDOWS = {"chg_1d": 1, "chg_5d": 5, "chg_21d": 21, "chg_63d": 63, "chg_252d": 252}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _latest_summary(root: Path, prefix: str) -> dict[str, Any]:
    if not root.is_dir():
        return {}
    for directory in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True):
        if directory.name.startswith(prefix):
            summary = _load_json(directory / "summary.json")
            if summary:
                return summary
    return {}


def expected_session(now: datetime) -> date | None:
    """Most recent NYSE session whose close has already happened."""
    today = now.astimezone(UTC).date()
    try:
        due = due_market_dates(after=today - timedelta(days=10), as_of=today, now=now)
    except MarketCalendarError:
        return None
    return due[-1] if due else None


def _sessions_behind(last: date | None, now: datetime) -> int | None:
    if last is None:
        return None
    try:
        return len(due_market_dates(after=last, as_of=now.astimezone(UTC).date(), now=now))
    except MarketCalendarError:
        return None


def _annualized_volatility(closes: list[float], window: int) -> float | None:
    tail = closes[-(window + 1) :]
    if len(tail) < window + 1:
        return None
    returns = [tail[i] / tail[i - 1] - 1.0 for i in range(1, len(tail)) if tail[i - 1] > 0]
    if len(returns) < 2:
        return None
    return statistics.stdev(returns) * math.sqrt(252.0)


def _symbol_row(symbol: str, bars: list[tuple[date, float, float, int | None]]) -> dict[str, Any]:
    """bars: (date, close, adjusted_close, volume), oldest first."""
    row: dict[str, Any] = {"symbol": symbol, "last_date": None, "close": None, "spark": []}
    if not bars:
        return row
    adjusted = [bar[2] for bar in bars]
    row["last_date"] = bars[-1][0].isoformat()
    row["close"] = bars[-1][1]
    for name, window in RETURN_WINDOWS.items():
        base = adjusted[-1 - window] if len(adjusted) > window else None
        row[name] = adjusted[-1] / base - 1.0 if base else None
    row["vol_21d"] = _annualized_volatility(adjusted, 21)
    row["vol_252d"] = _annualized_volatility(adjusted, 252)
    year = adjusted[-252:]
    row["from_52w_high"] = adjusted[-1] / max(year) - 1.0
    row["from_52w_low"] = adjusted[-1] / min(year) - 1.0
    volumes = [bar[3] for bar in bars[-22:-1] if bar[3]]
    last_volume = bars[-1][3]
    row["volume"] = last_volume
    row["volume_vs_21d"] = (
        last_volume / statistics.fmean(volumes) if last_volume and volumes else None
    )
    row["spark"] = adjusted[-SPARK_POINTS:]
    return row


def _load_bars(
    warehouse: Path, symbols: list[str], since: date
) -> dict[str, list[tuple[date, float, float, int | None]]]:
    placeholders = ", ".join("?" for _ in symbols)
    with duckdb.connect(str(warehouse), read_only=True) as connection:
        rows = connection.execute(
            f"""
            SELECT symbol, date, close, coalesce(adjusted_close, close), volume
            FROM market_prices_eod_latest
            WHERE symbol IN ({placeholders}) AND date >= ? AND close IS NOT NULL
            ORDER BY symbol, date
            """,  # noqa: S608 - placeholders only, values are bound
            [*symbols, since],
        ).fetchall()
    bars: dict[str, list[tuple[date, float, float, int | None]]] = {s: [] for s in symbols}
    for symbol, day, close, adjusted, volume in rows:
        bars[symbol].append((day, float(close), float(adjusted), volume))
    return bars


def build_monitor(
    runtime_root: Path, watchlist_path: Path, *, now: datetime | None = None
) -> dict[str, object]:
    now = now or datetime.now(UTC)
    artifacts = runtime_root / "artifacts"
    watchlist = [str(ticker).upper() for ticker in _load_json(watchlist_path).get("tickers", [])]
    coverage = {
        row.get("ticker"): row
        for row in _load_json(runtime_root / "terminal" / "terminal.json").get("companies", [])
        if isinstance(row, dict)
    }
    quant = _latest_summary(artifacts / "quant", "quant-")
    portfolio = quant.get("latest_portfolio") or {}
    weights = {
        position.get("symbol"): position
        for position in portfolio.get("positions", [])
        if isinstance(position, dict)
    }

    warehouse = runtime_root / "data" / "atlas.duckdb"
    warehouse_state = "ok"
    bars: dict[str, list[tuple[date, float, float, int | None]]] = {s: [] for s in watchlist}
    if not warehouse.is_file():
        warehouse_state = "missing"
    elif watchlist:
        try:
            since = now.date() - timedelta(days=HISTORY_CALENDAR_DAYS)
            bars = _load_bars(warehouse, watchlist, since)
        except duckdb.Error:
            # A job is writing; the terminal keeps its previous rows and says so.
            warehouse_state = "busy"

    session = expected_session(now)
    rows = []
    for symbol in watchlist:
        row = _symbol_row(symbol, bars.get(symbol, []))
        last = date.fromisoformat(row["last_date"]) if row["last_date"] else None
        row["sessions_behind"] = _sessions_behind(last, now)
        cover = coverage.get(symbol, {})
        row["name"] = cover.get("company_name")
        row["readiness"] = cover.get("research_readiness")
        row["research_as_of"] = cover.get("research_as_of")
        row["open_questions"] = cover.get("open_questions")
        row["alerts"] = cover.get("alerts")
        position = weights.get(symbol, {})
        row["model_weight"] = position.get("target_weight")
        row["factor_score"] = position.get("factor_score")
        rows.append(row)

    payload: dict[str, object] = {
        "schema_version": 1,
        "generated_at": now.isoformat(),
        "warehouse": warehouse_state,
        "expected_session": session.isoformat() if session else None,
        "rows": rows,
        "model": {
            "run_id": quant.get("run_id"),
            "as_of": quant.get("as_of"),
            "decision_date": portfolio.get("decision_date"),
            "strategy": quant.get("strategy"),
        },
        "recommendation": None,
        "live_trading": False,
    }
    payload["attention"] = _attention(runtime_root, payload, quant)
    return payload


def _attention(
    runtime_root: Path, monitor: dict[str, object], quant: dict[str, Any]
) -> list[dict[str, object]]:
    """Ordered list of what is wrong now, each with the job that fixes it when there is one."""
    artifacts = runtime_root / "artifacts"
    items: list[dict[str, object]] = []
    rows = monitor["rows"]
    assert isinstance(rows, list)
    session = monitor["expected_session"]

    if monitor["warehouse"] == "missing":
        items.append(
            {
                "severity": "critical",
                "code": "no_data",
                "message": "No hay base de datos de mercado todavía.",
                "job": "prices",
            }
        )
    elif monitor["warehouse"] == "ok":
        behind = [row for row in rows if (row.get("sessions_behind") or 0) > 0]
        missing = [row["symbol"] for row in rows if row.get("last_date") is None]
        if behind or missing:
            worst = max((row["sessions_behind"] for row in behind), default=0)
            names = ", ".join([row["symbol"] for row in behind] + missing)
            items.append(
                {
                    "severity": "critical" if worst > 1 or missing else "warning",
                    "code": "prices_stale",
                    "message": (
                        f"{len(behind) + len(missing)} de {len(rows)} sin el cierre del "
                        f"{session}: {names}. Atraso máximo {worst} sesiones."
                    ),
                    "job": "prices",
                }
            )

    latest_price = max((row["last_date"] for row in rows if row.get("last_date")), default=None)
    quant_as_of = quant.get("data_end") or quant.get("as_of")
    if latest_price and quant_as_of and str(quant_as_of) < latest_price:
        items.append(
            {
                "severity": "warning",
                "code": "quant_behind",
                "message": (
                    f"La última corrida quant usa datos hasta {quant_as_of}; "
                    f"hay precios hasta {latest_price}."
                ),
                "job": "ops",
            }
        )
    elif not quant:
        items.append(
            {
                "severity": "warning",
                "code": "no_quant",
                "message": "No hay ninguna corrida quant.",
                "job": "ops",
            }
        )

    operations = _latest_summary(artifacts / "operations", "ops-")
    ops_status = operations.get("status")
    if ops_status in {"blocked", "degraded"}:
        blocked = ops_status == "blocked"
        alerts_path = artifacts / "operations" / str(operations.get("run_id")) / "alerts.json"
        try:
            alerts = json.loads(alerts_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            alerts = []
        detail = "; ".join(str(alert.get("message")) for alert in alerts if isinstance(alert, dict))
        state = "quedó bloqueado" if blocked else "terminó con avisos"
        items.append(
            {
                "severity": "critical" if blocked else "warning",
                "code": f"ops_{ops_status}",
                "message": (
                    f"El último ciclo de operación ({operations.get('as_of')}) {state}"
                    + (f": {detail}" if detail else ".")
                ),
                "job": "cycle" if blocked else None,
            }
        )

    phase4 = _latest_summary(artifacts / "phase4", "phase4-")
    missing_sessions = phase4.get("missing_paper_sessions") or 0
    if phase4 and (
        missing_sessions
        or phase4.get("reconciliation_passed") is False
        or phase4.get("session_continuity_passed") is False
    ):
        items.append(
            {
                "severity": "critical",
                "code": "phase4_integrity",
                "message": (
                    f"Fase 4 ({phase4.get('as_of')}): {missing_sessions} sesiones paper sin "
                    "capturar o reconciliación/continuidad sin aprobar."
                ),
                "job": "phase4",
            }
        )

    for row in rows:
        if row.get("alerts"):
            items.append(
                {
                    "severity": "warning",
                    "code": "research_alert",
                    "message": f"{row['symbol']}: {row['alerts']} alerta(s) de investigación.",
                    "job": None,
                    "symbol": row["symbol"],
                }
            )
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(items, key=lambda item: order.get(str(item["severity"]), 3))
