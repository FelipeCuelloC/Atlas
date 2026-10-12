import json
import re
import shutil
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

import pytest
from test_tes_catalog import T3, URL, make_runtime, revise_last_day, weekdays

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.catalog import verify_catalog
from atlas_finance.fixed_income.publish import (
    build_monitor,
    export_colpulse,
    latest_monitor,
    publication_gate,
    svg,
)
from atlas_finance.fixed_income.publish import export as export_mod
from atlas_finance.fixed_income.publish import monitor as monitor_mod
from atlas_finance.fixed_income.publish import raster as raster_mod
from atlas_finance.fixed_income.quality import Observation
from atlas_finance.fixed_income.store import FixedIncomeStore
from atlas_finance.runtime import ATLAS_CONFIG_ENV, config_root

REVIEWED = {"reviewed": True, "reviewed_on": "2026-11-01", "note": "ok"}


@pytest.fixture(scope="module")
def closed_gate_config(tmp_path_factory):
    """Copy of config/ whose publication gate is closed.

    The shipped ``config/tes_publication.json`` records the owner's current decision and may
    legitimately say "reviewed"; these tests need the gate closed whatever it says."""
    target = tmp_path_factory.mktemp("gate") / "config"
    shutil.copytree(config_root(), target)
    (target / "tes_publication.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "banrep_reuse_reviewed": False,
                "reviewed_on": None,
                "note": "prueba: revision no registrada",
            }
        ),
        encoding="utf-8",
    )
    return target


@pytest.fixture(autouse=True)
def _closed_publication_gate(closed_gate_config: Path, monkeypatch):
    monkeypatch.setenv(ATLAS_CONFIG_ENV, str(closed_gate_config))


@pytest.fixture
def world(tmp_path):
    runtime, manifest, _ = make_runtime(tmp_path)
    return runtime, date.fromisoformat(manifest["as_of"])


def files_of(runtime, result):
    folder = runtime / result["path"]
    return {
        p.name: p.read_text(encoding="utf-8")
        for p in folder.iterdir()
        if p.suffix in {".html", ".svg"}
    }


def test_gate_default_is_not_reviewed_and_custom_files(tmp_path):
    gate = publication_gate()
    assert gate["reviewed"] is False and gate["reviewed_on"] is None and gate["note"]
    path = tmp_path / "gate.json"
    path.write_text(
        '{"schema_version":1,"banrep_reuse_reviewed":true,"reviewed_on":"2026-11-01","note":"x"}'
    )
    assert publication_gate(path) == {"reviewed": True, "reviewed_on": "2026-11-01", "note": "x"}
    path.write_text(
        '{"schema_version":1,"banrep_reuse_reviewed":true,"reviewed_on":null,"note":""}'
    )
    assert publication_gate(path)["reviewed"] is False
    assert publication_gate(tmp_path / "missing.json")["reviewed"] is False
    path.write_text("{no json")
    assert publication_gate(path)["reviewed"] is False


def test_svg_primitives_are_deterministic():
    curves = [
        {
            "name": "Hoy",
            "nodes": [(1, 12.4), (5, 12.9), (10, 13.06)],
            "model": [(1, 12.4), (3, 12.74), (10, 13.06)],
        },
        {"name": "1a", "nodes": [(1, 9.27), (5, 11.03), (10, 12.03)]},
    ]
    line = [{"name": "s", "points": [(0, 1.0), (1, 2.5), (2, 2.0)], "markers": True}]
    bars = [{"label": "a", "pct": 40.0, "text": "p40"}, {"label": "b", "pct": None, "text": ""}]

    def render():
        return (
            svg.curve_chart(curves, title="t"),
            svg.line_chart(line, title="l"),
            svg.percentile_bars(bars, title="p"),
            svg.table(["a", "b"], [[1, 2]], [50, 50]),
        )

    first, second = render(), render()
    assert first == second
    assert (
        "stroke-dasharray" in first[0] and "<circle" in first[0] and "<script" not in "".join(first)
    )
    assert not re.search(r"nan|inf|-0\.00", "".join(first))
    assert all(s.startswith("<svg") and s.endswith("</svg>") for s in first)


def test_monitor_refuses_stale_data_unless_allowed(world):
    runtime, as_of = world
    with pytest.raises(FixedIncomeError, match="atrasados"):
        build_monitor(runtime, today=as_of + timedelta(days=30), raster=False)
    assert latest_monitor(runtime) is None
    result = build_monitor(
        runtime, allow_stale=True, today=as_of + timedelta(days=30), raster=False
    )
    assert result["stale"] and result["business_days_behind"] > 5
    texts = files_of(runtime, result)
    for name in ("page.html", "card.svg"):
        assert f"DATOS ATRASADOS {result['business_days_behind']} días hábiles" in texts[name]


def test_monitor_draft_stamp_when_gate_not_reviewed_and_clean_when_reviewed(world, monkeypatch):
    runtime, as_of = world
    draft = build_monitor(runtime, today=as_of + timedelta(days=1), raster=False)
    assert draft["draft"] and not draft["stale"]
    texts = files_of(runtime, draft)
    assert "BORRADOR PRIVADO" in texts["page.html"] and "BORRADOR PRIVADO" in texts["card.svg"]
    assert "DATOS ATRASADOS" not in texts["page.html"]
    monkeypatch.setattr(monitor_mod, "publication_gate", lambda: REVIEWED)
    reviewed = build_monitor(runtime, today=as_of + timedelta(days=1), raster=False)
    assert reviewed["instance_id"] != draft["instance_id"]
    texts = files_of(runtime, reviewed)
    assert (
        "BORRADOR PRIVADO" not in texts["page.html"] and "BORRADOR PRIVADO" not in texts["card.svg"]
    )


def test_monitor_is_sealed_idempotent_and_verifiable(world):
    runtime, as_of = world
    today = as_of + timedelta(days=1)
    first = build_monitor(runtime, today=today, raster=False)
    second = build_monitor(runtime, today=today, raster=False)
    assert first["created"] and not second["created"]
    assert first["instance_id"] == second["instance_id"]
    assert {"artifact.json", "page.html", "card.svg"} <= set(first["files"])
    latest = latest_monitor(runtime)
    assert latest["instance_id"] == first["instance_id"] and latest["as_of"] == as_of.isoformat()
    assert verify_catalog(runtime)["ok"]
    page = runtime / first["path"] / "page.html"
    page.write_text(page.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert not verify_catalog(runtime)["ok"]


def test_page_content_sections_and_no_external_resources(world):
    runtime, as_of = world
    result = build_monitor(runtime, today=as_of, raster=False)
    texts = files_of(runtime, result)
    page, card = texts["page.html"], texts["card.svg"]
    for needle in (
        "Qué no dice este monitor",
        "Próximos eventos",
        "Pronósticos propios",
        "Sensibilidad",
        "Forwards",
        "Fuentes y construcción",
        "no asesoría de inversión",
        as_of.isoformat(),
    ):
        assert needle in page, needle
    assert 'viewBox="0 0 1200 627"' in card and "xmlns=" in card
    assert "http" not in re.sub(r'xmlns="http://www.w3.org/2000/svg"', "", card)
    assert not re.search(r"<(script|link|iframe|img|object|embed)\b", page, re.I)
    assert not re.search(r"url\(\s*['\"]?https?:", page + card, re.I)
    assert "NaN" not in page and "nan" not in re.sub(r"[a-z]nan|nan[a-z]", "", page.lower())

    class Collect(HTMLParser):
        def __init__(self):
            super().__init__()
            self.bad = []

        def handle_starttag(self, tag, attrs):
            for key, value in attrs:
                if key == "src":
                    self.bad.append((tag, key, value))
                if key == "href" and tag != "a":
                    self.bad.append((tag, key, value))
                if key == "href" and tag == "a" and not str(value).startswith("https://"):
                    self.bad.append((tag, key, value))

    collector = Collect()
    collector.feed(page)
    assert collector.bad == []
    assert page.count("<a href=") >= 1


def test_raster_is_optional(world, monkeypatch):
    runtime, as_of = world
    monkeypatch.setattr(raster_mod, "find_edge", lambda: None)
    result = build_monitor(runtime, today=as_of, raster=True)
    assert result["raster"] == "edge_missing"
    sidecar = json.loads((runtime / result["path"] / "raster.json").read_text(encoding="utf-8"))
    assert sidecar["status"] == "edge_missing" and sidecar["png"] is None
    assert "card.png" not in result["files"] or result["files"].count("card.png") == 0
    assert verify_catalog(runtime)["ok"]


def test_export_no_data_never_raises_and_manifest_is_valid(tmp_path):
    out = tmp_path / "out"
    result = export_colpulse(tmp_path / "runtime", out)
    assert result["status"] == "no_data" and result["files"] == {}
    manifest = json.loads((out / "manifest.json").read_text(encoding="ascii"))
    assert manifest["schema"] == "atlas.tes.export.v1" and manifest["as_of"] is None
    assert manifest["recommendation"] is None and manifest["investment_ready"] is False
    assert manifest["live_trading"] is False and manifest["publication"]["reviewed"] is False
    assert sorted(p.name for p in out.iterdir()) == ["manifest.json"]


def test_export_source_consulted_on_comes_from_tes_receipts(world, tmp_path):
    runtime, _ = world
    out = tmp_path / "pkg"
    first = export_colpulse(runtime, out)
    assert first["source_consulted_on"] == "2027-06-01"
    on_disk = json.loads((out / "manifest.json").read_text(encoding="ascii"))
    assert on_disk["source_consulted_on"] == "2027-06-01" and on_disk["errors"] == []
    date.fromisoformat(on_disk["source_consulted_on"])
    # A later consultation of a non-TES source (policy rate) must not move the date.
    later_policy = [Observation("policy_rate", date(2025, 1, 1), 9.0)]
    FixedIncomeStore(runtime).record("policy", b"pol-late", URL, "v1", later_policy, [], T3)
    assert export_colpulse(runtime, out)["source_consulted_on"] == "2027-06-01"


def test_export_source_consulted_on_follows_the_tes_revision(world, tmp_path):
    runtime, _ = world
    days = weekdays(date(2025, 1, 1), 420)
    revise_last_day(runtime, days)
    result = export_colpulse(runtime, tmp_path / "pkg")
    assert result["source_consulted_on"] == "2027-06-03"
    assert result["errors"] == []


def test_export_source_consulted_on_is_null_without_data(tmp_path):
    out = tmp_path / "out"
    result = export_colpulse(tmp_path / "runtime", out)
    assert result["source_consulted_on"] is None
    manifest = json.loads((out / "manifest.json").read_text(encoding="ascii"))
    assert manifest["source_consulted_on"] is None


def test_public_export_is_refused_without_review(world, tmp_path):
    runtime, _ = world
    out = tmp_path / "pkg"
    with pytest.raises(FixedIncomeError, match="revision"):
        export_colpulse(runtime, out, public=True)
    assert not out.exists()


def test_draft_and_public_export_packages(world, monkeypatch, tmp_path):
    runtime, as_of = world
    build_monitor(runtime, today=as_of, raster=False)
    out = tmp_path / "pkg"
    draft = export_colpulse(runtime, out)
    assert draft["status"] == "draft" and draft["as_of"] == as_of.isoformat()
    assert set(draft["files"]) == {"snapshot.json", "series.json", "forecasts.json", "card.svg"}
    from hashlib import sha256

    for name, digest in draft["files"].items():
        assert sha256((out / name).read_bytes()).hexdigest() == digest
    series_text = (out / "series.json").read_text(encoding="ascii")
    assert "NaN" not in series_text
    series = json.loads(series_text)
    assert series["schema"] == "atlas.tes.series.v1" and len(series["series"]) == 20
    by_id = {s["indicator_id"]: s for s in series["series"]}
    assert (
        by_id["cop_10y"]["obs_status"] == "official"
        and by_id["slope_10_1"]["obs_status"] == "derived"
    )
    assert by_id["cop_10y"]["source_hash"] and by_id["cop_10y"]["source_url"].startswith("https://")
    assert all(isinstance(v[1], (int, float)) for s in series["series"] for v in s["values"])
    assert (out / "snapshot.json").read_bytes() == (
        runtime
        / json.loads((runtime / "fixed-income/analytics/latest.json").read_text())["path"]
        / "snapshot.json"
    ).read_bytes()
    assert json.loads((out / "forecasts.json").read_text())["recommendation"] is None
    for module in (export_mod,):
        monkeypatch.setattr(module, "publication_gate", lambda: REVIEWED)
    public = export_colpulse(runtime, out, public=True)
    assert public["status"] == "ok" and public["publication"] == {
        "reviewed": True,
        "reviewed_on": "2026-11-01",
    }
