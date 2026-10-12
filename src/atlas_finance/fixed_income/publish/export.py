"""Package for ColPulse: ``manifest.json`` first-class, always valid, never raises for no data."""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.catalog.chain import sha256_bytes
from atlas_finance.fixed_income.catalog.source import load_analytics
from atlas_finance.fixed_income.forecasts import forecasts_payload
from atlas_finance.fixed_income.publish.gate import publication_gate
from atlas_finance.fixed_income.publish.monitor import latest_monitor
from atlas_finance.fixed_income.store import BOGOTA, FixedIncomeStore
from atlas_finance.project_focus import DISCLAIMER

MANIFEST_SCHEMA = "atlas.tes.export.v1"
SERIES_SCHEMA = "atlas.tes.series.v1"
_COP = ("tes_cop_1y", "tes_cop_5y", "tes_cop_10y")
DEPENDS = {
    "cop_1y": ("tes_cop_1y",),
    "cop_5y": ("tes_cop_5y",),
    "cop_10y": ("tes_cop_10y",),
    "uvr_1y": ("tes_uvr_1y",),
    "uvr_5y": ("tes_uvr_5y",),
    "uvr_10y": ("tes_uvr_10y",),
    "slope_10_1": ("tes_cop_10y", "tes_cop_1y"),
    "slope_10_5": ("tes_cop_10y", "tes_cop_5y"),
    "slope_5_1": ("tes_cop_5y", "tes_cop_1y"),
    "butterfly": _COP,
    "spread_1y_policy": ("tes_cop_1y", "policy_rate"),
    "fwd_1y4y": ("tes_cop_1y", "tes_cop_5y"),
    "fwd_5y5y": ("tes_cop_5y", "tes_cop_10y"),
    "fwd_1y9y": ("tes_cop_1y", "tes_cop_10y"),
    "bei_1y": ("tes_cop_1y", "tes_uvr_1y"),
    "bei_5y": ("tes_cop_5y", "tes_uvr_5y"),
    "bei_10y": ("tes_cop_10y", "tes_uvr_10y"),
    "bei_fwd_5y5y": ("tes_cop_5y", "tes_cop_10y", "tes_uvr_5y", "tes_uvr_10y"),
    "real_policy_ex_ante": ("policy_rate", "tes_cop_1y", "tes_uvr_1y"),
    "real_policy_ex_post": ("policy_rate", "ipc_index"),
}


def default_export_dir(runtime: Path) -> Path:
    return Path(runtime) / "fixed-income" / "export" / "colpulse"


def _json(value) -> bytes:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, indent=1, sort_keys=False).encode(
        "ascii"
    )


def _write(folder: Path, name: str, data: bytes) -> None:
    temp = folder / f".{name}.{uuid.uuid4().hex[:8]}.tmp"
    temp.write_bytes(data)
    os.replace(temp, folder / name)


def _series(analytics) -> dict:
    snap, ts = analytics.snapshot, analytics.timeseries
    inputs = {i["series"]: i for i in snap.get("inputs") or []}
    entries = []
    for metric in snap.get("metrics") or []:
        mid = metric["id"]
        deps = [inputs[s] for s in DEPENDS.get(mid, ()) if s in inputs]
        primary = deps[0] if deps else {}
        values = [
            [d, v]
            for d, v in zip(ts["dates"], ts["series"].get(mid, []), strict=False)
            if v is not None
        ]
        entries.append(
            {
                "indicator_id": mid,
                "label": metric["label"],
                "unit": metric["unit"],
                "obs_status": "official" if metric["exactness"] == "published" else "derived",
                "exactness": metric["exactness"],
                "source_url": primary.get("source_url"),
                "source_hash": primary.get("raw_sha256"),
                "inputs": [
                    {
                        "series": d["series"],
                        "source_url": d["source_url"],
                        "source_hash": d["raw_sha256"],
                    }
                    for d in deps
                ],
                "values": values,
            }
        )
    return {"schema": SERIES_SCHEMA, "series": entries}


def _source_consulted_on(runtime: Path, snapshot: dict) -> str | None:
    """Bogota calendar day of the latest ``ok`` receipt for the raw files behind the TES curve.

    The store records when each raw file was fetched or imported (``receipts.consulted_at``);
    nothing else stands in for it. ``None`` when no such receipt exists."""
    store = FixedIncomeStore(runtime)
    digests = {
        i["raw_sha256"]
        for i in snapshot.get("inputs") or []
        if str(i.get("series", "")).startswith("tes_") and i.get("raw_sha256")
    }
    batches = {b["batch_id"] for b in store.batches() if b["raw_sha256"] in digests}
    stamps = [
        datetime.fromisoformat(r["consulted_at"])
        for r in store.receipts()
        if r["status"] == "ok" and r["batch_id"] in batches
    ]
    return max(stamps).astimezone(BOGOTA).date().isoformat() if stamps else None


def export_colpulse(runtime: Path, out_dir: Path | None = None, *, public: bool = False) -> dict:
    """Write the ColPulse package and return its manifest (plus ``dir``).

    ``status``: ``no_data`` without an analytics build; ``ok`` only with ``public=True`` and a
    recorded Banrep review; otherwise ``draft``. ``public=True`` without review raises.
    """
    runtime = Path(runtime)
    gate = publication_gate()
    if public and not gate["reviewed"]:
        raise FixedIncomeError(
            "Exportacion publica rechazada: falta registrar la revision de reutilizacion de "
            f"Banco de la Republica ({gate['note']})"
        )
    folder = Path(out_dir) if out_dir else default_export_dir(runtime)
    folder.mkdir(parents=True, exist_ok=True)
    manifest: dict = {
        "schema": MANIFEST_SCHEMA,
        "status": "no_data",
        "exported_at": datetime.now(UTC).isoformat(),
        "as_of": None,
        "source_consulted_on": None,
        "analytics_build_id": None,
        "publication": {"reviewed": gate["reviewed"], "reviewed_on": gate["reviewed_on"]},
        "files": {},
        "attribution": [],
        "disclaimer": DISCLAIMER,
        "errors": [],
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    analytics = None
    try:
        analytics = load_analytics(runtime)
    except FixedIncomeError as exc:
        manifest["errors"].append(f"analytics: {exc}")
    if analytics is not None:
        files: dict[str, bytes] = {
            "snapshot.json": analytics.snapshot_bytes,
            "series.json": _json(_series(analytics)),
        }
        try:
            files["forecasts.json"] = _json(forecasts_payload(runtime))
        except RuntimeError as exc:  # damaged forecasts ledger must not stop the export
            manifest["errors"].append(f"forecasts: {exc}")
        monitor = latest_monitor(runtime)
        card = Path(monitor["dir"]) / "card.svg" if monitor else None
        if card is not None and card.is_file():
            files["card.svg"] = card.read_bytes()
            manifest["monitor_instance_id"] = monitor["instance_id"]
        for name, data in files.items():
            _write(folder, name, data)
        consulted_on = _source_consulted_on(runtime, analytics.snapshot)
        if consulted_on is None:
            manifest["errors"].append(
                "source_consulted_on: sin recibo de consulta de los originales TES"
            )
        manifest.update(
            status="ok" if public else "draft",
            as_of=analytics.as_of,
            source_consulted_on=consulted_on,
            analytics_build_id=analytics.build_id,
            files={name: sha256_bytes(data) for name, data in files.items()},
            attribution=list(analytics.snapshot.get("attribution") or []),
            disclaimer=analytics.snapshot.get("disclaimer") or DISCLAIMER,
        )
    _write(folder, "manifest.json", _json(manifest))
    return {**manifest, "dir": str(folder)}
