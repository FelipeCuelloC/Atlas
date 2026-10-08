"""Polled status must not re-hash every raw file; the full check stays available."""

from datetime import UTC, date, datetime

import pytest

from atlas_finance.fixed_income import FixedIncomeError, ingest, sources
from atlas_finance.fixed_income import status as status_module
from atlas_finance.fixed_income.status import fixed_income_status
from atlas_finance.fixed_income.store import FixedIncomeStore

NOW = datetime(2026, 10, 4, 20, tzinfo=UTC)
P = "Tasa de interés Cero Cupón, Títulos de Tesorería (TES), "


def tes_file():
    head = ["Periodo(MMM DD, AAAA)"] + [
        f"{P}{c} - {t}" for c in ("pesos", "UVR") for t in ("1 año", "5 años", "10 años")
    ]
    row = "2026/09/25;12,42;12,9;13,06;4,99;6,48;6,64"
    return (";".join(f'"{h}"' for h in head) + "\n" + row + "\n").encode()


def seeded(tmp_path):
    url = sources.load_sources()["tes"]["url"]
    ingest.import_source(tmp_path, "tes", url, tes_file(), "tes_csv", NOW)
    ingest.import_source(tmp_path, "tes", url, tes_file(), "tes_uvr_csv", NOW)
    return tmp_path


def test_status_lists_uvr_series_and_legal_rule_continuity(tmp_path):
    result = fixed_income_status(seeded(tmp_path), as_of=date(2026, 9, 28))
    names = {s["series"] for s in result["series"]}
    assert {"tes_uvr_1y", "tes_uvr_5y", "tes_uvr_10y"} <= names
    row = next(s for s in result["series"] if s["series"] == "tes_uvr_5y")
    assert row["last_value"] == 6.48
    assert row["continuity"]["status"] == "legal_holiday_rule"
    assert result["integrity"]["mode"] == "full"
    assert result["recommendation"] is None and result["live_trading"] is False


def test_polled_path_skips_hashing_until_store_changes(tmp_path, monkeypatch):
    runtime = seeded(tmp_path)
    status_module._INTEGRITY.clear()
    calls = []
    real = FixedIncomeStore.verify

    def counting(self):
        calls.append(1)
        return real(self)

    monkeypatch.setattr(FixedIncomeStore, "verify", counting)
    first = fixed_income_status(runtime, date(2026, 9, 28), verify=False)
    second = fixed_income_status(runtime, date(2026, 9, 28), verify=False)
    assert (first["integrity"]["mode"], second["integrity"]["mode"]) == ("full", "cached")
    assert len(calls) == 1
    fixed_income_status(runtime, date(2026, 9, 28))  # CLI default: always full
    assert len(calls) == 2
    ingest.import_source(
        runtime, "policy", sources.load_sources()["policy"]["url"],
        '"Periodo(MMM DD, AAAA)";"Tasa de política monetaria"\n"2026/10/04";12,25\n'.encode(),
        "policy_csv", NOW,
    )  # fmt: skip
    fixed_income_status(runtime, date(2026, 9, 28), verify=False)
    assert len(calls) == 3


def test_full_check_still_detects_tampering_that_cache_would_hide(tmp_path):
    runtime = seeded(tmp_path)
    fixed_income_status(runtime, date(2026, 9, 28), verify=False)
    raw = next((runtime / "fixed-income" / "raw").glob("*/source.bin"))
    raw.write_bytes(raw.read_bytes() + b"x")
    assert (
        fixed_income_status(runtime, date(2026, 9, 28), verify=False)["integrity"]["mode"]
        == "cached"
    )
    with pytest.raises(FixedIncomeError):
        fixed_income_status(runtime, date(2026, 9, 28))
    raw.unlink()
    with pytest.raises(FixedIncomeError):
        fixed_income_status(runtime, date(2026, 9, 28), verify=False)
