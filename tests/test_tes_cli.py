from __future__ import annotations

import json
import sys
import types
from datetime import date

import pytest
from test_tes_analytics_build import make_store

from atlas_finance import project_focus
from atlas_finance.fixed_income import FixedIncomeError, ingest
from atlas_finance.fixed_income import cli as tes_cli

FROZEN = project_focus.Focus(True, "2026-10-04", "2026-11-29")


def run(monkeypatch, capsys, tmp_path, *argv):
    from atlas_finance.cli import main

    monkeypatch.setattr(project_focus, "load_focus", lambda: FROZEN)
    monkeypatch.setattr(sys, "argv", ["atlas", "--runtime", str(tmp_path / "rt"), *argv])
    with pytest.raises(SystemExit) as result:
        main()
    out = capsys.readouterr().out
    return result.value.code, json.loads(out)


def stub(monkeypatch, name, **functions):
    module = types.ModuleType(f"atlas_finance.fixed_income.{name}")
    for key, value in functions.items():
        setattr(module, key, value)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return module


def test_tes_commands_survive_the_freeze_and_legacy_ones_do_not():
    for command in tes_cli.COMMANDS:
        assert command not in project_focus.FROZEN_COMMANDS
        project_focus.ensure_command_allowed(command, FROZEN)
    for command in ("company", "quant-run", "phase4-run", "research-ops", "world-run"):
        with pytest.raises(project_focus.FocusError, match="congelado"):
            project_focus.ensure_command_allowed(command, FROZEN)


def test_parser_accepts_the_documented_flags():
    from atlas_finance.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(["tes-analytics", "--as-of", "2026-09-25"])
    assert args.as_of == date(2026, 9, 25)
    assert parser.parse_args(["tes-monitor", "--allow-stale"]).allow_stale is True
    assert parser.parse_args(["tes-monitor"]).allow_stale is False
    export = parser.parse_args(["tes-export", "--public", "--out", "x"])
    assert export.public is True and str(export.out) == "x"
    forecast = parser.parse_args(
        [
            "tes-forecast-add",
            "--question",
            "q",
            "--outcomes",
            "a,b",
            "--probabilities",
            "0.6,0.4",
            "--resolves-on",
            "2026-12-31",
            "--rule-json",
            "{}",
        ]
    )
    assert forecast.resolves_on == date(2026, 12, 31)


def test_update_is_tolerant_when_sources_are_degraded(tmp_path, monkeypatch, capsys):
    make_store(tmp_path / "rt")
    monkeypatch.setattr(ingest, "import_inbox", lambda runtime: {"imported": [], "errors": []})
    monkeypatch.setattr(
        ingest,
        "update",
        lambda runtime: {
            "status": "partial",
            "errors": [{"source_id": "ipc", "error": "timeout"}],
            "degraded": [{"source_id": "ipc", "reason": "error", "detail": "timeout"}],
        },
    )
    code, out = run(monkeypatch, capsys, tmp_path, "tes-update")
    assert code == 0
    assert out["status"] == "partial"
    assert out["degraded"][0]["source_id"] == "ipc" and out["errors"][0]["error"] == "timeout"
    assert out["live_trading"] is False and out["recommendation"] is None


def test_update_never_raises_on_network_errors_but_fails_on_an_empty_store(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(ingest, "import_inbox", lambda runtime: {"imported": [], "errors": []})

    def down(runtime):
        raise OSError("sin red")

    monkeypatch.setattr(ingest, "update", down)
    code, out = run(monkeypatch, capsys, tmp_path, "tes-update")
    assert code == 2 and out["status"] == "error" and out["store_empty"] is True
    assert "sin red" in out["errors"][0]["error"]
    # With data already stored the same outage is a warning, not a failure.
    make_store(tmp_path / "rt")
    code, out = run(monkeypatch, capsys, tmp_path, "tes-update")
    assert code == 0 and out["status"] == "partial"


def test_inbox_failure_does_not_stop_the_network_update(tmp_path, monkeypatch, capsys):
    make_store(tmp_path / "rt")

    def broken(runtime):
        raise FixedIncomeError("bandeja ilegible")

    monkeypatch.setattr(ingest, "import_inbox", broken)
    monkeypatch.setattr(
        ingest, "update", lambda runtime: {"status": "updated_with_documented_gaps", "errors": []}
    )
    code, out = run(monkeypatch, capsys, tmp_path, "tes-update")
    assert code == 0 and out["status"] == "partial"
    assert out["update"]["status"] == "updated_with_documented_gaps"


def test_analytics_builds_for_real_and_is_idempotent(tmp_path, monkeypatch, capsys):
    make_store(tmp_path / "rt")
    code, first = run(monkeypatch, capsys, tmp_path, "tes-analytics")
    assert code == 0 and first["status"] == "ok"
    code, second = run(monkeypatch, capsys, tmp_path, "tes-analytics")
    assert second["result"]["build_id"] == first["result"]["build_id"]
    code, dated = run(monkeypatch, capsys, tmp_path, "tes-analytics", "--as-of", "2026-01-15")
    assert code == 0 and dated["result"]["as_of"] <= "2026-01-15"


def test_analytics_without_data_exits_two_with_json(tmp_path, monkeypatch, capsys):
    code, out = run(monkeypatch, capsys, tmp_path, "tes-analytics")
    assert code == 2 and out["status"] == "error" and out["error"]


def test_catalog_monitor_export_call_their_modules(tmp_path, monkeypatch, capsys):
    calls = []
    stub(monkeypatch, "catalog", build_catalog=lambda rt: calls.append("catalog") or {"n": 11})
    stub(
        monkeypatch,
        "publish",
        build_monitor=lambda rt, allow_stale=False: (
            calls.append(("monitor", allow_stale)) or {"instance_id": "m1"}
        ),
        export_colpulse=lambda rt, out_dir=None, public=False: (
            calls.append(("export", str(out_dir), public)) or {"status": "draft"}
        ),
    )
    assert run(monkeypatch, capsys, tmp_path, "tes-catalog-build")[1]["result"] == {"n": 11}
    assert run(monkeypatch, capsys, tmp_path, "tes-monitor")[0] == 0
    assert run(monkeypatch, capsys, tmp_path, "tes-monitor", "--allow-stale")[0] == 0
    code, out = run(monkeypatch, capsys, tmp_path, "tes-export", "--public", "--out", "dest")
    assert code == 0 and out["result"] == {"status": "draft"}
    assert calls == [
        "catalog",
        ("monitor", False),
        ("monitor", True),
        ("export", "dest", True),
    ]


def test_stale_refusal_and_unreviewed_public_export_exit_two(tmp_path, monkeypatch, capsys):
    def refuse_monitor(rt, allow_stale=False):
        raise FixedIncomeError("datos desactualizados")

    def refuse_export(rt, out_dir=None, public=False):
        raise FixedIncomeError("sin revisión registrada")

    stub(monkeypatch, "publish", build_monitor=refuse_monitor, export_colpulse=refuse_export)
    code, out = run(monkeypatch, capsys, tmp_path, "tes-monitor")
    assert code == 2 and out["status"] == "error" and "desactualizados" in out["error"]
    code, out = run(monkeypatch, capsys, tmp_path, "tes-export", "--public")
    assert code == 2 and "revisión" in out["error"]


def test_missing_sibling_module_is_a_clean_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "atlas_finance.fixed_income.publish", None)
    code, out = run(monkeypatch, capsys, tmp_path, "tes-monitor")
    assert code == 2 and out["status"] == "error"


def test_verify_combines_catalog_and_full_store_check(tmp_path, monkeypatch, capsys):
    make_store(tmp_path / "rt")
    stub(monkeypatch, "catalog", verify_catalog=lambda rt: {"ok": True, "errors": []})
    code, out = run(monkeypatch, capsys, tmp_path, "tes-verify")
    assert code == 0 and out["status"] == "ok" and out["store"]["status"] == "verified"
    stub(monkeypatch, "catalog", verify_catalog=lambda rt: {"ok": False, "errors": ["hash roto"]})
    code, out = run(monkeypatch, capsys, tmp_path, "tes-verify")
    assert code == 2 and out["status"] == "failed" and "hash roto" in out["errors"]


def test_verify_fails_when_a_raw_original_is_tampered(tmp_path, monkeypatch, capsys):
    make_store(tmp_path / "rt")
    stub(monkeypatch, "catalog", verify_catalog=lambda rt: {"ok": True, "errors": []})
    raw = next((tmp_path / "rt" / "fixed-income" / "raw").glob("*/source.bin"))
    raw.write_bytes(b"alterado")
    code, out = run(monkeypatch, capsys, tmp_path, "tes-verify")
    assert code == 2 and any("integridad" in item for item in out["errors"])


def test_forecast_add_passes_parsed_arguments_and_resolve_runs(tmp_path, monkeypatch, capsys):
    seen = {}

    def add_forecast(runtime, **kwargs):
        seen.update(kwargs)
        return {"forecast_id": "f1"}

    stub(
        monkeypatch,
        "forecasts",
        add_forecast=add_forecast,
        resolve_due=lambda runtime: {"resolved": 0},
    )
    code, out = run(
        monkeypatch,
        capsys,
        tmp_path,
        "tes-forecast-add",
        "--question",
        "¿Sube la tasa?",
        "--outcomes",
        "si, no",
        "--probabilities",
        "0.6,0.4",
        "--resolves-on",
        "2026-12-31",
        "--rule-json",
        '{"metric": "cop_10y", "op": ">", "value": 13}',
    )
    assert code == 0 and out["result"] == {"forecast_id": "f1"}
    assert seen["outcomes"] == ["si", "no"] and seen["probabilities"] == [0.6, 0.4]
    assert seen["resolves_on"] == date(2026, 12, 31) and seen["rule"]["metric"] == "cop_10y"
    assert run(monkeypatch, capsys, tmp_path, "tes-forecast-resolve")[1]["result"] == {
        "resolved": 0
    }


def test_forecast_add_rejects_malformed_arguments(tmp_path, monkeypatch, capsys):
    stub(monkeypatch, "forecasts", add_forecast=lambda *a, **k: pytest.fail("called"))
    base = [
        "tes-forecast-add",
        "--question",
        "q",
        "--outcomes",
        "a,b",
        "--probabilities",
        "0.6,0.4",
        "--resolves-on",
        "2026-12-31",
    ]
    for rule in ("not json", "[1]"):
        code, out = run(monkeypatch, capsys, tmp_path, *base, "--rule-json", rule)
        assert code == 2 and out["status"] == "error"
    code, out = run(
        monkeypatch,
        capsys,
        tmp_path,
        *base[:6],
        "x,y",
        *base[7:],
        "--rule-json",
        "{}",
    )
    assert code == 2


def test_legacy_frozen_command_still_fails_through_main(tmp_path, monkeypatch, capsys):
    code, out = run(monkeypatch, capsys, tmp_path, "company", "AAPL")
    assert code == 2 and "congelado" in out["error"]
    assert not (tmp_path / "rt").exists()
