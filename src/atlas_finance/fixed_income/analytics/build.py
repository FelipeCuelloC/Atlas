"""Load the observation panel and seal analytics builds.

Layout: ``<runtime>/fixed-income/analytics/<as_of>/<build_id>/{snapshot,timeseries,manifest}.json``
plus ``analytics/latest.json`` (the only mutable file; a copy of the latest manifest).
``manifest["path"]`` is relative to ``runtime``. A build is first written into a temporary
sibling folder with exclusive-create files and then renamed into place, so a half-written
build never appears under its final name. Builds with ``known_at`` set are historical
reconstructions and never move ``latest.json``.
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path

import numpy as np

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.analytics import ANALYTICS_VERSION
from atlas_finance.fixed_income.analytics.conventions import Conventions, load_conventions
from atlas_finance.fixed_income.analytics.metrics import metric_series, snapshot
from atlas_finance.fixed_income.store import FixedIncomeStore

TES_SERIES = (
    "tes_cop_1y",
    "tes_cop_5y",
    "tes_cop_10y",
    "tes_uvr_1y",
    "tes_uvr_5y",
    "tes_uvr_10y",
)
COP_NODES = TES_SERIES[:3]


@dataclass(frozen=True, eq=False)
class Panel:
    """Dates x series matrix of TES zero rates (percent), plus side series.

    ``policy`` and ``ipc`` hold (ISO date, value) pairs for ``policy_rate`` (percent) and
    ``ipc_index``; ``events`` the calendar events known at load time. These three extra
    fields are an addition to the contract and are covered by ``fingerprint``.
    """

    dates: tuple[str, ...]
    series: tuple[str, ...]
    values: np.ndarray
    inputs: tuple[dict, ...]
    fingerprint: str
    policy: tuple[tuple[str, float], ...] = ()
    ipc: tuple[tuple[str, float], ...] = ()
    events: tuple[dict, ...] = ()


def _known(event: dict, known_at) -> bool:
    if known_at is None:
        return True
    seen = event.get("first_seen")
    return bool(seen) and datetime.fromisoformat(str(seen)) <= known_at


def load_panel(runtime: Path, known_at=None) -> Panel:
    store = FixedIncomeStore(runtime)
    rows = store.observations(known_at)
    by_series: dict[str, list[dict]] = {}
    for row in rows:
        by_series.setdefault(row["series"], []).append(row)
    tes = tuple(s for s in TES_SERIES if s in by_series)
    dates = sorted({r["observed_on"] for s in tes for r in by_series[s]})
    position = {d: i for i, d in enumerate(dates)}
    values = np.full((len(dates), len(tes)), np.nan)
    for j, name in enumerate(tes):
        for r in by_series[name]:
            values[position[r["observed_on"]], j] = float(r["value"])
    inputs = []
    for name in (*tes, "policy_rate", "ipc_index"):
        if name not in by_series:
            continue
        data = by_series[name]
        last = max(data, key=lambda r: r["observed_on"])
        inputs.append(
            {
                "series": name,
                "source_id": last["source_id"],
                "source_url": last["source_url"],
                "last_observed_on": last["observed_on"],
                "rows": len(data),
                "raw_sha256": last["raw_sha256"],
            }
        )
    events = tuple(
        sorted(
            (e for e in store.events() if _known(e, known_at)),
            key=lambda e: (str(e.get("event_date")), str(e.get("event_id"))),
        )
    )
    digest = sha256()
    for row in rows:
        digest.update(
            f"{row['series']}|{row['observed_on']}|{float(row['value'])!r}|{row['raw_sha256']}\n".encode()
        )
    for event in events:
        key = (event.get("event_id"), event.get("event_date"), event.get("kind"))
        digest.update(f"event|{key}|{event.get('status')}|{event.get('title')}\n".encode())
    return Panel(
        dates=tuple(dates),
        series=tes,
        values=values,
        inputs=tuple(inputs),
        fingerprint=digest.hexdigest(),
        policy=tuple(
            (r["observed_on"], float(r["value"])) for r in by_series.get("policy_rate", [])
        ),
        ipc=tuple((r["observed_on"], float(r["value"])) for r in by_series.get("ipc_index", [])),
        events=events,
    )


def default_as_of(panel: Panel) -> date | None:
    """Last date on which all three COP nodes are present."""
    if any(name not in panel.series for name in COP_NODES):
        return None
    cols = [panel.series.index(n) for n in COP_NODES]
    full = np.all(np.isfinite(panel.values[:, cols]), axis=1)
    return date.fromisoformat(panel.dates[int(np.nonzero(full)[0][-1])]) if full.any() else None


# ---------------------------------------------------------------------------- JSON


def _clean(value):
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, np.ndarray):
        return _clean(value.tolist())
    if isinstance(value, (np.floating, float)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def _dumps(value, *, compact: bool = False) -> bytes:
    kwargs = {"separators": (",", ":")} if compact else {"indent": 1}
    return json.dumps(_clean(value), ensure_ascii=False, allow_nan=False, **kwargs).encode("utf-8")


def _sha(data: bytes) -> str:
    return sha256(data).hexdigest()


# ---------------------------------------------------------------------------- build


def _read_manifest(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build(
    runtime: Path,
    *,
    as_of: date | None = None,
    known_at=None,
    conventions: Conventions | None = None,
) -> dict:
    conv = conventions or load_conventions()
    panel = load_panel(runtime, known_at)
    as_of = as_of or default_as_of(panel)
    if as_of is None:
        raise FixedIncomeError("Sin fecha con los tres nodos COP; no hay nada que construir")
    as_of_iso = as_of.isoformat()
    vintage = "current_known_versions" if known_at is None else f"known_at:{known_at.isoformat()}"
    identity = f"{panel.fingerprint}|{ANALYTICS_VERSION}|{json.dumps(asdict(conv), sort_keys=True)}"
    if known_at is not None:
        identity += f"|{vintage}"
    build_id = _sha(identity.encode())[:16]

    root = Path(runtime) / "fixed-income" / "analytics"
    final = root / as_of_iso / build_id
    manifest = _read_manifest(final / "manifest.json")
    if manifest is None:
        manifest = _seal(panel, conv, as_of, as_of_iso, build_id, vintage, root, final, runtime)
    if known_at is None:
        _update_latest(root, manifest)
    return manifest


def _seal(panel, conv, as_of, as_of_iso, build_id, vintage, root, final, runtime) -> dict:
    doc = snapshot(panel, as_of, conv)
    doc["build_id"] = build_id
    doc["vintage"] = vintage
    n = sum(1 for d in panel.dates if d <= as_of_iso)
    dates, series = metric_series(panel, conv, n)
    timeseries = {
        "schema": "tes.analytics.timeseries.v1",
        "dates": dates,
        "series": {k: [_round(v) for v in arr] for k, arr in series.items()},
    }
    files = {"snapshot.json": _dumps(doc), "timeseries.json": _dumps(timeseries, compact=True)}
    manifest = {
        "schema": "tes.analytics.manifest.v1",
        "as_of": as_of_iso,
        "build_id": build_id,
        "built_at": datetime.now(UTC).isoformat(),
        "analytics_version": ANALYTICS_VERSION,
        "input_fingerprint": panel.fingerprint,
        "files": {name: _sha(data) for name, data in files.items()},
        "path": (Path("fixed-income") / "analytics" / as_of_iso / build_id).as_posix(),
    }
    tmp = root / f".tmp-{build_id}-{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True)
    try:
        for name, data in {**files, "manifest.json": _dumps(manifest)}.items():
            with (tmp / name).open("xb") as handle:
                handle.write(data)
        final.parent.mkdir(parents=True, exist_ok=True)
        try:
            tmp.rename(final)
        except OSError:
            existing = _read_manifest(final / "manifest.json")
            if existing is None:
                raise
            return existing
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return manifest


def _round(value):
    value = float(value)
    return round(value, 8) if np.isfinite(value) else None


def _update_latest(root: Path, manifest: dict) -> None:
    pointer = root / "latest.json"
    current = _read_manifest(pointer)
    if current == manifest:
        return
    if current is not None and (current.get("as_of"), 0) > (manifest["as_of"], 0):
        return
    temp = root / f".latest-{uuid.uuid4().hex[:8]}.tmp"
    temp.write_bytes(_dumps(manifest))
    os.replace(temp, pointer)


def latest(runtime: Path) -> dict | None:
    return _read_manifest(Path(runtime) / "fixed-income" / "analytics" / "latest.json")
