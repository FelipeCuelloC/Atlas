"""Closed set of builders: each one cuts a slice out of the sealed analytics snapshot."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from atlas_finance.fixed_income.catalog.source import Analytics

PERCENTILE_FIELDS = (
    "id",
    "label",
    "group",
    "unit",
    "exactness",
    "value",
    "pctile_1y",
    "pctile_5y",
    "pctile_all",
    "z_1y",
    "n_all",
    "change_1w",
    "change_1m",
    "change_1y",
)


def metrics_by(snapshot: dict, *, group: str | None = None, ids: tuple[str, ...] | None = None):
    rows = snapshot.get("metrics") or []
    if group is not None:
        rows = [m for m in rows if m.get("group") == group]
    if ids is not None:
        rows = [m for m in rows if m.get("id") in ids]
    return rows


def _curve(a: Analytics, runtime: Path) -> dict:
    s = a.snapshot
    return {
        "nodes": s.get("nodes"),
        "policy_rate": s.get("policy_rate"),
        "curve": s.get("curve"),
        "metrics": metrics_by(s, group="curva"),
    }


def _forwards(a: Analytics, runtime: Path) -> dict:
    s = a.snapshot
    return {
        "nodes": {"cop": (s.get("nodes") or {}).get("cop")},
        "metrics": metrics_by(s, group="forwards"),
    }


def _bei(a: Analytics, runtime: Path) -> dict:
    s = a.snapshot
    return {"nodes": s.get("nodes"), "metrics": metrics_by(s, group="inflacion")}


def _real(a: Analytics, runtime: Path) -> dict:
    s = a.snapshot
    return {
        "policy_rate": s.get("policy_rate"),
        "ipc": s.get("ipc"),
        "metrics": metrics_by(s, group="real") + metrics_by(s, ids=("bei_1y",)),
    }


def _percentiles(a: Analytics, runtime: Path) -> dict:
    rows = [{k: m.get(k) for k in PERCENTILE_FIELDS} for m in a.snapshot.get("metrics") or []]
    return {
        "metrics": rows,
        "windows": {
            "pctile_1y": "252 obs",
            "pctile_5y": "1260 obs",
            "pctile_all": "toda la muestra",
        },
        "change_unit": "bp",
    }


def _pca(a: Analytics, runtime: Path) -> dict:
    return {"pca": a.snapshot.get("pca")}


def _par_bonds(a: Analytics, runtime: Path) -> dict:
    return {"par_bonds": a.snapshot.get("par_bonds"), "nodes": a.snapshot.get("nodes")}


def _scenarios(a: Analytics, runtime: Path) -> dict:
    curve = a.snapshot.get("curve") or {}
    return {
        "scenarios": a.snapshot.get("scenarios"),
        "tau": curve.get("tau"),
        "tau_sensitivity_bp": curve.get("tau_sensitivity_bp"),
    }


def _events(a: Analytics, runtime: Path) -> dict:
    return {"events": a.snapshot.get("events")}


def _forecasts(a: Analytics, runtime: Path) -> dict:
    from atlas_finance.fixed_income.forecasts import forecasts_payload

    return forecasts_payload(runtime)


BUILDERS: dict[str, Callable[[Analytics, Path], dict]] = {
    "curve_slice": _curve,
    "forwards_slice": _forwards,
    "bei_slice": _bei,
    "real_slice": _real,
    "percentiles_slice": _percentiles,
    "pca_slice": _pca,
    "par_bonds_slice": _par_bonds,
    "scenarios_slice": _scenarios,
    "events_slice": _events,
    "forecasts": _forecasts,
}
EXTERNAL_BUILDERS = frozenset({"monitor"})
BUILDER_IDS = frozenset(BUILDERS) | EXTERNAL_BUILDERS


def relevant_flags(flags: list[str], data: dict, product: dict) -> list[str]:
    """Snapshot flags that apply to one product (carry/roll and event flags stay with theirs)."""
    ids = {m.get("id") for m in data.get("metrics", []) if isinstance(m, dict)}
    out = []
    for flag in flags:
        if flag.startswith("carry_roll_null") and product["builder"] != "par_bonds_slice":
            continue
        if flag.startswith("event_study") and product["builder"] != "events_slice":
            continue
        if flag.startswith("metric_unavailable:") and flag.split(":", 1)[1] not in ids:
            continue
        out.append(flag)
    return out


def exactness_map(data: dict, product: dict) -> dict:
    by_metric = {
        m["id"]: m.get("exactness")
        for m in data.get("metrics", [])
        if isinstance(m, dict) and m.get("id")
    }
    out: dict = {"summary": product["exactness"]}
    if by_metric:
        out["by_metric"] = by_metric
    if product["builder"] in ("par_bonds_slice", "scenarios_slice"):
        out["by_item"] = "model"
    return out
