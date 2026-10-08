from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.fixed_income.bizdays import legal_calendar, load_closures
from atlas_finance.fixed_income.quality import SERIES, continuity
from atlas_finance.fixed_income.sources import load_sources
from atlas_finance.fixed_income.store import BOGOTA, FixedIncomeStore
from atlas_finance.project_focus import DISCLAIMER

_INTEGRITY: dict[str, tuple[tuple, dict]] = {}


def _store_key(store: FixedIncomeStore) -> tuple:
    key = []
    for path in (store.db, store.db.with_name(store.db.name + ".wal")):
        try:
            info = path.stat()
            key.append((info.st_mtime_ns, info.st_size))
        except OSError:
            key.append(None)
    return tuple(key)


def _integrity(store: FixedIncomeStore, verify: bool) -> dict:
    """Full hash verification, or a cached result while the store files are unchanged.

    The cached path still checks that every raw original exists; only content hashing
    is skipped. `verify=True` always re-hashes everything and refreshes the cache."""
    key, name = _store_key(store), str(store.root)
    cached = _INTEGRITY.get(name)
    if not verify and cached and cached[0] == key:
        digests = {b["raw_sha256"] for b in store.batches()}
        if all((store.root / "raw" / d / "source.bin").is_file() for d in digests):
            return cached[1] | {"mode": "cached"}
    result = store.verify() | {"mode": "full"}
    _INTEGRITY[name] = (key, result)
    return result


def fixed_income_status(runtime: Path, as_of: date | None = None, verify: bool = True) -> dict:
    """`verify=False` is for polled callers (UI): reuses the last full check while the store
    is unchanged. The CLI keeps the default `verify=True` (hash every raw file)."""
    cutoff = as_of or datetime.now(UTC).astimezone(BOGOTA).date()
    store = FixedIncomeStore(runtime)
    integrity = _integrity(store, verify)
    calendar = legal_calendar(load_closures())
    rows = [r for r in store.observations() if r["observed_on"] <= cutoff.isoformat()]
    receipts = store.receipts()
    calendar_events = store.events()
    sources = []
    for sid, source in load_sources().items():
        source_rows = [r for r in rows if r["source_id"] == sid]
        queries = [r for r in receipts if r["source_id"] == sid]
        source_events = [e for e in calendar_events if e["source_id"] == sid]
        sources.append(
            source
            | {
                "observations": len(source_rows),
                "events": len(source_events),
                "last_consulted_at": queries[0]["consulted_at"] if queries else None,
                "last_attempt_status": queries[0]["status"] if queries else "not_attempted",
                "last_error": queries[0]["detail"]
                if queries and queries[0]["status"] == "error"
                else None,
                "last_data_date": max((r["observed_on"] for r in source_rows), default=None),
            }
        )
    series = []
    for name, spec in SERIES.items():
        points = [r for r in rows if r["series"] == name]
        last = points[-1] if points else None
        dates = [date.fromisoformat(r["observed_on"]) for r in points]
        age = (cutoff - max(dates)).days if dates else None
        freshness = "empty"
        if last:
            freshness = (
                "publication_calendar_unverified"
                if spec[4] == "monthly"
                else "age_alert"
                if age > (7 if spec[4] == "daily_business" else 2)
                else "recent_observation"
            )
            if spec[4] == "monthly" and any(
                e["kind"] == "ipc_release"
                and e["status"] == "scheduled"
                and e["event_date"] >= cutoff.isoformat()
                for e in calendar_events
            ):
                freshness = "next_release_scheduled"
        series.append(
            {
                "series": name,
                "source_id": spec[0],
                "unit": spec[1],
                "count": len(points),
                "first_date": points[0]["observed_on"] if points else None,
                "last_date": last["observed_on"] if last else None,
                "last_value": last["value"] if last else None,
                "age_days": age,
                "freshness": freshness,
                "continuity": continuity(dates, spec[4], calendar),
                "last_provenance": last,
            }
        )
    events = sorted(
        [e for e in calendar_events if e["event_date"] >= cutoff.isoformat()],
        key=lambda e: (e["event_date"], e["event_id"]),
    )
    loaded = bool(rows or events)
    return {
        "schema_version": 1,
        "status": "partial" if loaded else "empty",
        "as_of": cutoff.isoformat(),
        "vintage": "current_known_versions",
        "sources": sources,
        "series": series,
        "events": events,
        "integrity": integrity,
        "observations": len(rows),
        "batches": len(store.batches()),
        "forecast_count": 0,
        "gaps": [
            "Subastas y calendario IRC: permiso pendiente",
            "Continuidad TES: calendario legal por regla, no calendario oficial de sesiones",
        ]
        + (
            ["Índice IPC total: carga pendiente"]
            if not any(r["series"] == "ipc_index" for r in rows)
            else []
        )
        + (
            ["Próxima publicación IPC: fecha oficial pendiente de verificar"]
            if not any(e["kind"] == "ipc_release" and e["status"] == "scheduled" for e in events)
            else []
        ),
        "disclaimer": DISCLAIMER,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
