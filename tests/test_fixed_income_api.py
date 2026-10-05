from datetime import date

from atlas_finance.frontend_data import AtlasReadModel
from atlas_finance.local_api import AtlasApiRouter


def test_fixed_income_route_is_readonly_empty_and_research_only(tmp_path):
    root = tmp_path / "runtime"
    response = AtlasApiRouter(AtlasReadModel(root)).dispatch("/api/fixed-income/status")
    assert response.status == 200
    assert response.payload["status"] == "empty"
    assert response.payload["recommendation"] is None
    assert response.payload["investment_ready"] is False
    assert response.payload["live_trading"] is False
    assert not root.exists()


def test_status_exposes_actual_coverage_and_known_calendar_gap(tmp_path):
    from atlas_finance.fixed_income.ingest import import_source
    from atlas_finance.fixed_income.status import fixed_income_status

    import_source(
        tmp_path,
        "policy",
        "https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria",
        b'"Periodo(MMM DD, AAAA)";"Tasa de pol\xc3\xadtica monetaria"\n"2026/10/04";12,25\n',
        "policy_csv",
    )
    result = fixed_income_status(tmp_path, as_of=date(2026, 10, 4))
    row = next(s for s in result["series"] if s["series"] == "policy_rate")
    assert row["count"] == 1
    assert row["last_value"] == 12.25
    assert row["last_date"] == "2026-10-04"
    assert result["status"] == "partial"
    assert (
        next(s for s in result["sources"] if s["source_id"] == "auctions")["status"] == "restricted"
    )
    assert next(s for s in result["series"] if s["series"] == "ipc_index")["count"] == 0


def test_cli_offline_empty_is_actionable_and_does_not_create_data(tmp_path, monkeypatch, capsys):
    import sys

    import pytest

    from atlas_finance.cli import main

    root = tmp_path / "runtime"
    monkeypatch.setattr(
        sys, "argv", ["atlas", "--runtime", str(root), "fixed-income-update", "--offline"]
    )
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "originales" in capsys.readouterr().out
    assert not root.exists()
