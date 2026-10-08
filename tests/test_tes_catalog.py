import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.analytics.build import build
from atlas_finance.fixed_income.catalog import (
    InstanceNotFound,
    build_catalog,
    list_instances,
    load_registry,
    read_instance,
    verify_catalog,
)
from atlas_finance.fixed_income.catalog.builders import BUILDER_IDS
from atlas_finance.fixed_income.quality import Observation
from atlas_finance.fixed_income.store import FixedIncomeStore

URL = "https://www.banrep.gov.co/test"
T1 = datetime(2027, 6, 1, 12, tzinfo=UTC)
T3 = datetime(2027, 6, 3, 12, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[1]
PRODUCTS = {
    "curva",
    "forwards",
    "inflacion-implicita",
    "tasa-real",
    "percentiles",
    "pca",
    "carry-roll",
    "sensibilidad",
    "eventos-banrep",
    "monitor-semanal",
    "pronosticos",
}


def weekdays(start: date, count: int) -> list[date]:
    out, day = [], start
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def tes_rows(days, offset=0):
    rows = []
    for i, day in enumerate(days, start=offset):
        wave = 0.3 * math.sin(i / 17)
        base = {"1y": 10.0 + wave + 0.002 * i, "5y": 10.6 + wave + 0.001 * i, "10y": 10.9 + wave}
        for tenor, value in base.items():
            rows.append(Observation(f"tes_cop_{tenor}", day, round(value, 4)))
            rows.append(Observation(f"tes_uvr_{tenor}", day, round(value - 5.0, 4)))
    return rows


def ipc_rows():
    rows, level = [], 120.0
    for k in range(30):
        year, month = 2024 + k // 12, k % 12 + 1
        end = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
        level *= 1.004 + 0.0002 * (k % 3)
        rows.append(Observation("ipc_index", end, round(level, 4), "index_2018_100"))
    return rows


def make_runtime(tmp_path, n_days=420, build_now=True):
    """Real store + real analytics build. Returns (runtime, manifest, days)."""
    store = FixedIncomeStore(tmp_path)
    days = weekdays(date(2025, 1, 1), n_days)
    store.record("tes", b"tes-a", URL, "v1", tes_rows(days), [], T1)
    policy = [
        Observation("policy_rate", d, 9.0 + 0.25 * ((i // 40) % 4)) for i, d in enumerate(days)
    ]
    store.record("policy", b"pol", URL, "v1", policy, [], T1)
    store.record("ipc", b"ipc", URL, "v1", ipc_rows(), [], T1)
    event = {
        "event_id": "br1",
        "title": "Reunion de la Junta",
        "kind": "policy_decision",
        "event_date": "2099-01-01",
        "status": "scheduled",
    }
    store.record("banrep_calendar", b"cal", URL, "v1", [], [event], T1)
    return tmp_path, (build(tmp_path) if build_now else None), days


def revise_last_day(runtime, days):
    """A later batch with different values for the last date: same as_of, new build id."""
    FixedIncomeStore(runtime).record(
        "tes", b"tes-revision", URL, "v1", tes_rows(days[-1:], offset=len(days) + 60), [], T3
    )
    return build(runtime)


def test_registry_matches_contract_and_methods_anchors():
    registry = load_registry()
    assert {p["product_id"] for p in registry} == PRODUCTS
    methods = (ROOT / "docs" / "METHODS_TES.md").read_text(encoding="utf-8")
    for product in registry:
        assert product["builder"] in BUILDER_IDS
        assert product["method_ref"].startswith("docs/METHODS_TES.md#")
        anchor = product["method_ref"].split("#", 1)[1]
        assert f'<a id="{anchor}"></a>' in methods, anchor
        assert product["title"] and product["question"] and product["attribution_ids"]
        assert isinstance(product["public"], bool)


def test_instruments_ships_empty_with_schema():
    doc = json.loads((ROOT / "config" / "tes_instruments.json").read_text(encoding="utf-8"))
    assert doc["instruments"] == []
    assert {
        "isin",
        "coupon",
        "maturity",
        "currency",
        "source_url",
        "consulted_on",
        "verified_by",
    } <= set(doc["fields"])


def test_build_catalog_creates_one_instance_per_data_product_and_is_idempotent(tmp_path):
    runtime, manifest, _ = make_runtime(tmp_path)
    first = build_catalog(runtime)
    assert first["status"] == "ok" and first["as_of"] == manifest["as_of"]
    assert {e["product_id"] for e in first["created"]} == PRODUCTS - {"monitor-semanal"}
    ledger = runtime / "fixed-income" / "ledgers" / "catalog.jsonl"
    before = ledger.read_bytes()
    second = build_catalog(runtime)
    assert second["created"] == [] and len(second["unchanged"]) == 10
    assert ledger.read_bytes() == before
    assert verify_catalog(runtime) == {"ok": True, "errors": [], "checked": 10}
    envelope = read_instance(runtime, "curva", first["instances"]["curva"])
    assert envelope["schema"] == "tes.curva.v1" and envelope["supersedes"] is None
    assert envelope["recommendation"] is None and envelope["live_trading"] is False
    assert envelope["analytics_build_id"] == manifest["build_id"]
    assert envelope["data"]["nodes"]["cop"] and envelope["attribution"]
    assert {
        m["id"]
        for m in read_instance(runtime, "percentiles", first["instances"]["percentiles"])["data"][
            "metrics"
        ]
    } >= {"cop_1y", "bei_5y"}
    listing = {p["product_id"]: p for p in list_instances(runtime)}
    assert len(listing["curva"]["instances"]) == 1
    assert listing["curva"]["instances"][0]["superseded_by"] is None
    assert listing["monitor-semanal"]["instances"] == []


def test_changed_input_supersedes_previous_instance(tmp_path):
    runtime, manifest, days = make_runtime(tmp_path)
    first = build_catalog(runtime)
    revised = revise_last_day(runtime, days)
    assert revised["as_of"] == manifest["as_of"] and revised["build_id"] != manifest["build_id"]
    second = build_catalog(runtime)
    assert {e["product_id"] for e in second["created"]} >= {"curva", "forwards"}
    new_id, old_id = second["instances"]["curva"], first["instances"]["curva"]
    assert new_id != old_id
    assert read_instance(runtime, "curva", new_id)["supersedes"] == old_id
    rows = {p["product_id"]: p for p in list_instances(runtime)}["curva"]["instances"]
    assert {r["instance_id"]: r["superseded_by"] for r in rows} == {old_id: new_id, new_id: None}
    assert verify_catalog(runtime)["ok"]


def test_verify_detects_artifact_and_ledger_tampering(tmp_path):
    runtime, _, _ = make_runtime(tmp_path)
    ids = build_catalog(runtime)["instances"]
    artifact = runtime / "fixed-income" / "catalog" / "curva"
    path = next(artifact.glob("*/*/artifact.json"))
    original = path.read_bytes()
    path.write_bytes(original.replace(b'"1": 10', b'"1": 11', 1))
    assert path.read_bytes() != original
    report = verify_catalog(runtime)
    assert not report["ok"] and any("curva" in e for e in report["errors"])
    with pytest.raises(FixedIncomeError):
        read_instance(runtime, "curva", ids["curva"])
    path.write_bytes(original)
    assert verify_catalog(runtime)["ok"]
    ledger = runtime / "fixed-income" / "ledgers" / "catalog.jsonl"
    lines = ledger.read_text(encoding="utf-8").splitlines()
    k = next(i for i, line in enumerate(lines) if ids["pca"] in line)
    lines[k] = lines[k].replace(ids["pca"], "0" * 16)
    ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")
    broken = verify_catalog(runtime)
    assert not broken["ok"] and broken["errors"]


def test_read_instance_is_path_traversal_safe(tmp_path):
    runtime, _, _ = make_runtime(tmp_path)
    ids = build_catalog(runtime)["instances"]
    for product, instance in (
        ("..", ids["curva"]),
        ("../curva", ids["curva"]),
        ("curva", "../../../../analytics"),
        ("curva", "0" * 16),
        ("nope", ids["curva"]),
        ("forwards", ids["curva"]),
    ):
        with pytest.raises(InstanceNotFound):
            read_instance(runtime, product, instance)


def test_build_catalog_without_analytics_reports_no_data(tmp_path):
    result = build_catalog(tmp_path)
    assert result["status"] == "no_data" and result["created"] == []
    assert verify_catalog(tmp_path)["ok"]
