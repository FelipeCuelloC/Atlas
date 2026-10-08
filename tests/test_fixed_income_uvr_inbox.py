"""UVR series, inbox import and quieter updater. Synthetic, offline."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from atlas_finance.fixed_income import FixedIncomeError, ingest, parsers, quality, sources
from atlas_finance.fixed_income.store import FixedIncomeStore

NOW = datetime(2026, 10, 4, 20, tzinfo=UTC)
P = "Tasa de interés Cero Cupón, Títulos de Tesorería (TES), "


def tes7(rows=None):
    head = ["Periodo(MMM DD, AAAA)"] + [
        f"{P}{curve} - {term}"
        for curve in ("pesos", "UVR")
        for term in ("1 año", "5 años", "10 años")
    ]
    rows = rows or ["2026/09/24;12,39;12,8;12,94;5,07;6,39;6,54", "2026/09/25;12,42;12,9;13,06;;;"]
    return ("﻿" + ";".join(f'"{h}"' for h in head) + "\n" + "\n".join(rows) + "\n").encode()


POLICY = '"Periodo(MMM DD, AAAA)";"Tasa de política monetaria"\n"2026/10/04";12,25\n'.encode()


def test_parse_tes_uvr_skips_blanks_without_filling():
    result = parsers.parse_tes_uvr(tes7())
    assert [(r.series, r.observed_on, r.value, r.unit) for r in result] == [
        ("tes_uvr_1y", date(2026, 9, 24), 5.07, "percent"),
        ("tes_uvr_5y", date(2026, 9, 24), 6.39, "percent"),
        ("tes_uvr_10y", date(2026, 9, 24), 6.54, "percent"),
    ]
    for name in ("tes_uvr_1y", "tes_uvr_5y", "tes_uvr_10y"):
        assert quality.SERIES[name] == quality.SERIES["tes_cop_1y"]
    with pytest.raises(FixedIncomeError):
        parsers.parse_tes_uvr(b"<html>Error</html>")


def test_tes_csv_replay_semantics_unchanged_and_uvr_is_separate_format(tmp_path):
    assert ingest.PARSER_VERSION == "h1-v1"
    assert [r.series for r in parsers.parse_tes(tes7())] == [
        "tes_cop_1y",
        "tes_cop_5y",
        "tes_cop_10y",
    ] * 2
    url = sources.load_sources()["tes"]["url"]
    first = ingest.import_source(tmp_path, "tes", url, tes7(), "tes_csv", NOW)
    assert first["observations"] == 6
    ingest.import_source(tmp_path, "tes", url, tes7(), "tes_uvr_csv", NOW)
    parsers_stored = sorted(b["parser"] for b in FixedIncomeStore(tmp_path).batches())
    assert parsers_stored == ["tes_csv:h1-v1", "tes_uvr_csv:h1-v1"]
    assert ingest.replay(tmp_path, NOW)["batches_replayed"] == 2
    series = {r["series"] for r in FixedIncomeStore(tmp_path).observations()}
    assert {"tes_cop_1y", "tes_uvr_10y"} <= series


def test_uvr_format_is_not_authorised_for_other_sources(tmp_path):
    url = sources.load_sources()["policy"]["url"]
    with pytest.raises(FixedIncomeError):
        ingest.import_source(tmp_path, "policy", url, tes7(), "tes_uvr_csv", NOW)


def inbox(tmp_path):
    folder = tmp_path / "fixed-income" / "inbox"
    folder.mkdir(parents=True)
    return folder


def test_inbox_imports_sniffs_moves_and_is_idempotent(tmp_path):
    from test_fixed_income_dane import workbook

    folder = inbox(tmp_path)
    (folder / "tes.csv").write_bytes(tes7())
    (folder / "tpm.csv").write_bytes(POLICY)
    (folder / "anex.xlsx").write_bytes(workbook(month="Enero"))
    (folder / "notas.txt").write_text("hola")
    (folder / "dato.csv").write_bytes(b"a;b\n1;2\n")
    result = ingest.import_inbox(tmp_path, NOW)
    assert sorted((i["file"], i["format"]) for i in result["imported"]) == [
        ("anex.xlsx", "ipc_xlsx"),
        ("tes.csv", "tes_csv"),
        ("tes.csv", "tes_uvr_csv"),
        ("tpm.csv", "policy_csv"),
    ]
    assert all(i["inserted"] for i in result["imported"])
    assert sorted(s["file"] for s in result["skipped"]) == ["dato.csv", "notas.txt"]
    assert result["errors"] == []
    assert sorted(p.name for p in folder.iterdir() if p.is_file()) == ["dato.csv", "notas.txt"]
    assert len(list((folder / "processed").iterdir())) == 3
    assert all(
        "_" in p.name and len(p.name.split("_")[0]) == 64 for p in (folder / "processed").iterdir()
    )

    store = FixedIncomeStore(tmp_path)
    before = (
        len(store.batches()),
        len(store.observations()),
        len(store.observations(history=True)),
    )
    (folder / "again.csv").write_bytes(tes7())
    (folder / "tpm.csv").write_bytes(POLICY)
    again = ingest.import_inbox(tmp_path, datetime(2026, 10, 5, 20, tzinfo=UTC))
    assert all(i["already_imported"] and not i["inserted"] for i in again["imported"])
    assert len(again["imported"]) == 3
    after = (len(store.batches()), len(store.observations()), len(store.observations(history=True)))
    assert after == before
    assert not (folder / "again.csv").exists()
    assert ingest.replay(tmp_path, NOW)["batches_replayed"] == before[0]


def test_inbox_error_leaves_file_and_reports(tmp_path):
    folder = inbox(tmp_path)
    future = POLICY.replace(b"2026/10/04", b"2099/01/01")
    (folder / "futuro.csv").write_bytes(future)
    result = ingest.import_inbox(tmp_path, NOW)
    assert result["imported"] == [] and len(result["errors"]) == 1
    assert (folder / "futuro.csv").exists()
    assert not (folder / "processed").exists()


def test_inbox_missing_folder_is_created_and_empty(tmp_path):
    assert ingest.import_inbox(tmp_path, NOW) == {"imported": [], "skipped": [], "errors": []}


def test_redirect_error_names_rejected_target():
    guard = ingest.SourceRedirect("ipc")
    with pytest.raises(FixedIncomeError, match=r"https://evil\.test/file\.xlsx"):
        guard.redirect_request(None, None, 302, "redirect", {}, "https://evil.test/file.xlsx")


def test_auto_false_source_is_skipped_without_error_receipt(tmp_path):
    registry = sources.load_sources()
    assert registry["policy"]["auto"] is False
    assert registry["tes"].get("auto", True) is True
    calls = []

    def fetcher(sid, url):
        calls.append((sid, url))
        raise FixedIncomeError("synthetic unavailable")

    result = ingest.update(tmp_path, fetcher=fetcher)
    assert not any(sid == "policy" for sid, _ in calls)
    assert all(e["source_id"] != "policy" for e in result["errors"])
    assert {"source_id": "policy", "reason": "auto_disabled"} in result["degraded"]
    failed = {d["source_id"] for d in result["degraded"] if d["reason"] == "error"}
    assert failed == {e["source_id"] for e in result["errors"]}
    assert all(r["source_id"] != "policy" for r in FixedIncomeStore(tmp_path).receipts())


def test_auto_must_be_boolean(tmp_path):
    payload = json.loads(
        Path(sources.config_root() / "fixed_income_sources.json").read_text("utf-8")
    )
    payload["sources"][0]["auto"] = "no"
    path = tmp_path / "s.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(FixedIncomeError):
        sources.load_sources(path)
