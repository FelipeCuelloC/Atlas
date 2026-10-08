# ruff: noqa: E501
"""Weekly monitor: seals ``monitor-semanal`` as a catalogue product (page.html + card.svg)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.analytics.conventions import load_conventions
from atlas_finance.fixed_income.bizdays import business_days_between, load_closures
from atlas_finance.fixed_income.catalog import (
    instance_id_for,
    load_registry,
    seal_instance,
)
from atlas_finance.fixed_income.catalog.chain import catalog_ledger_path, read_catalog_ledger
from atlas_finance.fixed_income.catalog.source import load_analytics
from atlas_finance.fixed_income.forecasts import forecasts_payload
from atlas_finance.fixed_income.publish import raster as raster_mod
from atlas_finance.fixed_income.publish.gate import publication_gate
from atlas_finance.fixed_income.publish.render import compose, render_card, render_page
from atlas_finance.fixed_income.store import BOGOTA

PRODUCT_ID = "monitor-semanal"


def _closures():
    try:
        return load_closures()
    except FixedIncomeError:
        return frozenset()


def _monitor_dir(runtime: Path, record: dict) -> Path:
    return Path(runtime) / record["path"]


def _files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.is_file()) if folder.is_dir() else []


def latest_monitor(runtime: Path) -> dict | None:
    """``{instance_id, as_of, dir, path, files}`` of the newest sealed monitor, or ``None``."""
    runtime = Path(runtime)
    try:
        records = [
            r
            for r in read_catalog_ledger(catalog_ledger_path(runtime))
            if r.get("kind") == "instance" and r["product_id"] == PRODUCT_ID
        ]
    except RuntimeError:
        return None
    if not records:
        return None
    best = max(records, key=lambda r: (r["as_of"], r["sequence"]))
    folder = _monitor_dir(runtime, best)
    if not folder.is_dir():
        return None
    return {
        "instance_id": best["instance_id"],
        "as_of": best["as_of"],
        "dir": str(folder),
        "path": best["path"],
        "files": _files(folder),
    }


def build_monitor(
    runtime: Path,
    *,
    allow_stale: bool = False,
    today: date | None = None,
    raster: bool = True,
    now: datetime | None = None,
) -> dict:
    """Seal the weekly monitor from the latest analytics, forecasts and events.

    Raises ``FixedIncomeError`` when there is no analytics build or the TES data is older than
    ``stale_business_days`` (unless ``allow_stale``, which stamps the page and card instead).
    """
    runtime = Path(runtime)
    analytics = load_analytics(runtime)
    if analytics is None:
        raise FixedIncomeError("Sin analisis TES sellado: ejecute tes-build antes del monitor")
    conventions = load_conventions()
    today = today or datetime.now(BOGOTA).date()
    behind = max(0, business_days_between(date.fromisoformat(analytics.as_of), today, _closures()))
    stale = behind > conventions.stale_business_days
    if stale and not allow_stale:
        raise FixedIncomeError(
            f"Datos TES atrasados {behind} dias habiles (limite {conventions.stale_business_days}); "
            "actualice los datos o use allow_stale"
        )
    gate = publication_gate()
    content = compose(
        analytics,
        forecasts_payload(runtime),
        gate,
        behind if stale else None,
        conventions.stale_business_days,
        list(analytics.snapshot.get("inputs") or []),
    )
    instance_id = instance_id_for(PRODUCT_ID, analytics.build_id, content)
    files = {
        "page.html": render_page(content, instance_id).encode("utf-8"),
        "card.svg": render_card(content, instance_id).encode("utf-8"),
    }
    product = next(p for p in load_registry() if p["product_id"] == PRODUCT_ID)
    envelope, created = seal_instance(
        runtime, product, analytics, content, extra_files=files, now=now
    )
    folder = (
        runtime
        / "fixed-income"
        / "catalog"
        / PRODUCT_ID
        / analytics.as_of
        / envelope["instance_id"]
    )
    raster_status = None
    if raster and not (folder / "raster.json").is_file():
        raster_status = raster_mod.rasterize(folder)["status"]
    return {
        "instance_id": envelope["instance_id"],
        "as_of": analytics.as_of,
        "dir": str(folder),
        "path": folder.relative_to(runtime).as_posix(),
        "files": _files(folder),
        "created": created,
        "draft": not gate["reviewed"],
        "stale": stale,
        "business_days_behind": behind,
        "raster": raster_status,
    }
