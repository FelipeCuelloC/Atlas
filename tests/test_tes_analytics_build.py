import json
import math
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.analytics import build as build_mod
from atlas_finance.fixed_income.analytics.build import build, latest, load_panel
from atlas_finance.fixed_income.analytics.conventions import load_conventions
from atlas_finance.fixed_income.analytics.metrics import METRIC_IDS, snapshot
from atlas_finance.fixed_income.quality import Observation
from atlas_finance.fixed_income.store import FixedIncomeStore

URL = "https://www.banrep.gov.co/test"
T1 = datetime(2027, 6, 1, 12, tzinfo=UTC)
T2 = datetime(2027, 6, 2, 12, tzinfo=UTC)


def _weekdays(start: date, count: int) -> list[date]:
    out, day = [], start
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def _tes_rows(days, *, uvr: bool, offset: int = 0):
    rows = []
    for i, day in enumerate(days, start=offset):
        wave = 0.3 * math.sin(i / 17)
        base = {"1y": 10.0 + wave + 0.002 * i, "5y": 10.6 + wave + 0.001 * i, "10y": 10.9 + wave}
        for tenor, value in base.items():
            rows.append(Observation(f"tes_cop_{tenor}", day, round(value, 4)))
            if uvr:
                rows.append(Observation(f"tes_uvr_{tenor}", day, round(value - 5.0, 4)))
    return rows


def _policy_rows(first: date, last: date):
    rows, day = [], first
    while day <= last:
        value = 9.0 + 0.25 * (((day - first).days // 40) % 4)
        rows.append(Observation("policy_rate", day, value))
        day += timedelta(days=1)
    return rows


def _ipc_rows():
    rows, level = [], 120.0
    for k in range(30):
        year, month = 2024 + k // 12, k % 12 + 1
        end = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
        level *= 1.004 + 0.0002 * (k % 3)
        rows.append(Observation("ipc_index", end, round(level, 4), "index_2018_100"))
    return rows


def make_store(tmp_path, *, uvr=True, n_days=420, split=None):
    """Create a store through the real record API. ``split`` = days in the first TES batch."""
    store = FixedIncomeStore(tmp_path)
    days = _weekdays(date(2025, 1, 1), n_days)
    if split:
        store.record("tes", b"tes-a", URL, "v1", _tes_rows(days[:split], uvr=uvr), [], T1)
        store.record(
            "tes", b"tes-b", URL, "v1", _tes_rows(days[split:], uvr=uvr, offset=split), [], T2
        )
    else:
        store.record("tes", b"tes-a", URL, "v1", _tes_rows(days, uvr=uvr), [], T1)
    store.record("policy", b"pol", URL, "v1", _policy_rows(days[0], days[-1]), [], T1)
    store.record("ipc", b"ipc", URL, "v1", _ipc_rows(), [], T1)
    event = {
        "event_id": "br1",
        "title": "Reunion de la Junta",
        "kind": "policy_decision",
        "event_date": "2099-01-01",
        "status": "scheduled",
    }
    store.record("banrep_calendar", b"cal", URL, "v1", [], [event], T1)
    return store, days


def _walk(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)
    else:
        yield obj


def _strict(path):
    def refuse(token):
        raise AssertionError(f"non-strict JSON constant {token}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=refuse)


def test_end_to_end_build_and_seal(tmp_path):
    _, days = make_store(tmp_path)
    manifest = build(tmp_path)
    assert manifest["as_of"] == days[-1].isoformat()
    folder = tmp_path / manifest["path"]
    assert sorted(p.name for p in folder.iterdir()) == [
        "manifest.json",
        "snapshot.json",
        "timeseries.json",
    ]
    snap, ts = _strict(folder / "snapshot.json"), _strict(folder / "timeseries.json")
    assert (
        snap["schema"] == "tes.analytics.snapshot.v1" and snap["build_id"] == manifest["build_id"]
    )
    assert [m["id"] for m in snap["metrics"]] == list(METRIC_IDS)
    assert len(METRIC_IDS) == 20
    assert snap["recommendation"] is None
    assert snap["investment_ready"] is False and snap["live_trading"] is False
    assert "conventions_unverified" in snap["flags"]
    assert snap["disclaimer"] and snap["attribution"]
    assert "uvr_unavailable" not in snap["flags"]
    by_id = {m["id"]: m for m in snap["metrics"]}
    assert all(by_id[i]["value"] is not None for i in METRIC_IDS if i != "real_policy_ex_post")
    assert by_id["slope_10_1"]["unit"] == "bp" and by_id["cop_1y"]["unit"] == "pct"
    nodes = snap["nodes"]["cop"]
    assert by_id["slope_10_1"]["value"] == pytest.approx((nodes["10"] - nodes["1"]) * 100)
    assert by_id["bei_5y"]["value"] == pytest.approx(
        ((1 + nodes["5"] / 100) / (1 + snap["nodes"]["uvr"]["5"] / 100) - 1) * 100, abs=1e-6
    )
    assert len(snap["curve"]["cop_ns"]) == len(snap["curve"]["tenors"]) == 19
    assert snap["curve"]["cop_ns"][0] == pytest.approx(nodes["1"])
    assert {s["id"] for s in snap["scenarios"]} >= {"parallel_up_100", "node_10_up_100"}
    up100 = next(s for s in snap["scenarios"] if s["id"] == "parallel_up_100")
    assert all(v < 0 for v in up100["price_change_pct"].values())
    assert {(b["curve"], b["tenor"]) for b in snap["par_bonds"]} == {
        (c, t) for c in ("cop", "uvr") for t in (1, 5, 10)
    }
    five = next(b for b in snap["par_bonds"] if b["curve"] == "cop" and b["tenor"] == 5)
    assert five["carry_roll"]["12m"]["total_bp"] is not None
    one = next(b for b in snap["par_bonds"] if b["curve"] == "cop" and b["tenor"] == 1)
    assert one["carry_roll"]["3m"]["carry_bp"] is None and one["carry_roll"]["3m"]["flag"]
    assert snap["pca"]["labels"] == ["1a", "5a", "10a"]
    assert sum(snap["pca"]["explained"]) == pytest.approx(1.0, abs=1e-4)
    assert snap["events"]["upcoming"][0]["kind"] == "policy_decision"
    assert snap["events"]["banrep_changes"]["n"] > 0
    assert snap["ipc"]["annual_pct"] is not None
    assert ts["series"].keys() == set(METRIC_IDS) | {"policy_rate"}
    assert all(len(v) == len(ts["dates"]) for v in ts["series"].values())
    assert ts["dates"][-1] == snap["as_of"]
    assert latest(tmp_path) == manifest
    # every sealed file hash in the manifest matches
    from hashlib import sha256

    for name, digest in manifest["files"].items():
        assert sha256((folder / name).read_bytes()).hexdigest() == digest


def test_rebuild_is_idempotent(tmp_path):
    make_store(tmp_path)
    first = build(tmp_path)
    folder = tmp_path / "fixed-income" / "analytics"
    before = sorted((p.relative_to(tmp_path), p.stat().st_mtime_ns) for p in folder.rglob("*"))
    second = build(tmp_path)
    after = sorted((p.relative_to(tmp_path), p.stat().st_mtime_ns) for p in folder.rglob("*"))
    assert second == first and before == after
    assert not [p for p in folder.iterdir() if p.name.startswith(".")]


def test_changed_inputs_make_new_build_and_move_latest(tmp_path):
    store, days = make_store(tmp_path, n_days=300)
    first = build(tmp_path)
    store.record(
        "tes",
        b"tes-extra",
        URL,
        "v1",
        _tes_rows(_weekdays(days[-1] + timedelta(days=1), 3), uvr=True, offset=300),
        [],
        T2,
    )
    second = build(tmp_path)
    assert second["build_id"] != first["build_id"] and second["as_of"] > first["as_of"]
    assert latest(tmp_path) == second
    # an older as_of does not move the pointer
    older = build(tmp_path, as_of=days[-1])
    assert older["as_of"] == days[-1].isoformat() and latest(tmp_path) == second


def test_behaviour_without_uvr(tmp_path):
    make_store(tmp_path, uvr=False)
    panel = load_panel(tmp_path)
    assert panel.series == ("tes_cop_1y", "tes_cop_5y", "tes_cop_10y")
    manifest = build(tmp_path)
    snap = _strict(tmp_path / manifest["path"] / "snapshot.json")
    by_id = {m["id"]: m for m in snap["metrics"]}
    for mid in ("uvr_1y", "uvr_5y", "uvr_10y", "bei_1y", "bei_5y", "bei_10y", "bei_fwd_5y5y"):
        assert by_id[mid]["value"] is None and by_id[mid]["pctile_all"] is None
    assert by_id["real_policy_ex_ante"]["value"] is None
    assert by_id["real_policy_ex_post"]["value"] is not None  # needs only policy and IPC
    assert by_id["cop_5y"]["value"] is not None
    assert "uvr_unavailable" in snap["flags"] and "metric_unavailable:bei_1y" in snap["flags"]
    assert snap["nodes"]["uvr"] == {"1": None, "5": None, "10": None}
    assert all(b["curve"] == "cop" for b in snap["par_bonds"])
    assert snap["curve"]["uvr_ns"] == [None] * 19
    ts = _strict(tmp_path / manifest["path"] / "timeseries.json")
    assert all(v is None for v in ts["series"]["bei_5y"])


def test_json_is_strict_everywhere(tmp_path):
    make_store(tmp_path, uvr=False, n_days=60)
    manifest = build(tmp_path)  # short history: many stats are null, none may be NaN
    folder = tmp_path / manifest["path"]
    for name in ("snapshot.json", "timeseries.json", "manifest.json"):
        text = (folder / name).read_text(encoding="utf-8")
        assert "NaN" not in text and "Infinity" not in text
        json.loads(text, parse_constant=lambda t: pytest.fail(t))
    assert all(
        not isinstance(v, float) or math.isfinite(v)
        for v in _walk(_strict(folder / "snapshot.json"))
    )


def test_known_at_excludes_later_vintages(tmp_path):
    _, days = make_store(tmp_path, n_days=300, split=200)
    full = load_panel(tmp_path)
    early = load_panel(tmp_path, known_at=T1 + timedelta(hours=1))
    assert len(full.dates) == 300 and len(early.dates) == 200
    assert max(early.dates) == days[199].isoformat()
    assert early.fingerprint != full.fingerprint
    assert full.inputs[0]["rows"] == 300 and early.inputs[0]["rows"] == 200
    manifest = build(tmp_path, known_at=T1 + timedelta(hours=1))
    assert manifest["as_of"] == days[199].isoformat()
    assert latest(tmp_path) is None  # historical reconstructions never move latest.json
    snap = _strict(tmp_path / manifest["path"] / "snapshot.json")
    assert snap["vintage"].startswith("known_at:")


def test_empty_store_raises(tmp_path):
    with pytest.raises(FixedIncomeError):
        build(tmp_path)
    assert latest(tmp_path) is None


def test_snapshot_percentiles_and_changes_on_synthetic_panel():
    n = 400
    dates = tuple(d.isoformat() for d in _weekdays(date(2025, 1, 1), n))
    ramp = np.linspace(10, 14, n)
    values = np.column_stack([ramp, ramp + 1, ramp + 1.5, ramp - 5, ramp - 4.5, ramp - 4.4])
    panel = build_mod.Panel(
        dates=dates,
        series=(
            "tes_cop_1y",
            "tes_cop_5y",
            "tes_cop_10y",
            "tes_uvr_1y",
            "tes_uvr_5y",
            "tes_uvr_10y",
        ),
        values=values,
        inputs=(),
        fingerprint="x",
        policy=((dates[0], 9.0),),
        ipc=(),
    )
    snap = snapshot(panel, date.fromisoformat(dates[-1]), load_conventions())
    cop1 = next(m for m in snap["metrics"] if m["id"] == "cop_1y")
    assert cop1["pctile_1y"] > 99 and cop1["pctile_all"] > 99
    assert cop1["n_all"] == n
    step = (14 - 10) / (n - 1)
    assert cop1["change_1w"] == pytest.approx(5 * step * 100, abs=1e-3)  # bp
    assert cop1["change_1y"] == pytest.approx(252 * step * 100, abs=1e-2)
    slope = next(m for m in snap["metrics"] if m["id"] == "slope_10_1")
    assert slope["value"] == pytest.approx(150.0) and slope["change_1m"] == pytest.approx(
        0, abs=1e-6
    )
    assert "ipc_unavailable" in snap["flags"]
    with pytest.raises(ValueError):
        snapshot(panel, date(2020, 1, 1), load_conventions())
