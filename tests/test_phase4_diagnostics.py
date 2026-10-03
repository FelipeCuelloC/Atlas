from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from pathlib import Path

import pytest


def test_diagnosis_reports_forecasts_violating_shadow_limits(tmp_path: Path, monkeypatch) -> None:
    from dataclasses import replace

    from test_shadow_portfolio import _write_forward_record

    import atlas_finance.phase4_diagnostics as diagnostics

    _write_forward_record(tmp_path)
    before = (tmp_path / "state/quant_forward_validation.jsonl").read_bytes()
    config = diagnostics.load_shadow_portfolio_config(Path("config/shadow_portfolio.json"))
    monkeypatch.setattr(
        diagnostics,
        "load_shadow_portfolio_config",
        lambda _: replace(config, maximum_position_weight=0.3),
    )
    result = diagnostics.inspect_phase4(
        tmp_path, as_of=date(2026, 1, 12), now=datetime(2026, 1, 12, 22, tzinfo=UTC)
    )
    assert "shadow_policy_violation" in result["blockers"]
    assert len(result["rejected_forecasts"]) == 1
    assert (tmp_path / "state/quant_forward_validation.jsonl").read_bytes() == before


def test_calendar_excludes_labor_day() -> None:
    from atlas_finance.market_calendar import due_market_dates

    assert due_market_dates(
        after=date(2026, 9, 4), as_of=date(2026, 9, 8), now=datetime(2026, 9, 8, 22, tzinfo=UTC)
    ) == [date(2026, 9, 8)]


def test_calendar_does_not_require_a_close_before_it_occurs() -> None:
    from atlas_finance.market_calendar import due_market_dates

    assert (
        due_market_dates(
            after=date(2026, 10, 1),
            as_of=date(2026, 10, 2),
            now=datetime(2026, 10, 2, 19, 59, tzinfo=UTC),
        )
        == []
    )
    assert due_market_dates(
        after=date(2026, 11, 25),
        as_of=date(2026, 11, 27),
        now=datetime(2026, 11, 27, 18, tzinfo=UTC),
    ) == [date(2026, 11, 27)]


def test_calendar_fails_closed_outside_supported_year() -> None:
    from atlas_finance.market_calendar import MarketCalendarError, due_market_dates

    with pytest.raises(MarketCalendarError, match="coverage"):
        due_market_dates(
            after=date(2027, 12, 31),
            as_of=date(2028, 1, 4),
            now=datetime(2028, 1, 4, 22, tzinfo=UTC),
        )


def test_calendar_crosses_into_2027_without_failing() -> None:
    from atlas_finance.market_calendar import due_market_dates

    # 1 January is a holiday and 2-3 January are a weekend.
    assert due_market_dates(
        after=date(2026, 12, 30),
        as_of=date(2027, 1, 4),
        now=datetime(2027, 1, 4, 22, tzinfo=UTC),
    ) == [date(2026, 12, 31), date(2027, 1, 4)]


def test_calendar_2027_observed_holidays_and_early_close() -> None:
    from atlas_finance.market_calendar import due_market_dates

    # Juneteenth falls on a Saturday and is observed on Friday 18 June.
    assert due_market_dates(
        after=date(2027, 6, 16),
        as_of=date(2027, 6, 21),
        now=datetime(2027, 6, 21, 22, tzinfo=UTC),
    ) == [date(2027, 6, 17), date(2027, 6, 21)]
    # The day after Thanksgiving closes at 13:00 New York time, 18:00 UTC.
    assert due_market_dates(
        after=date(2027, 11, 24),
        as_of=date(2027, 11, 26),
        now=datetime(2027, 11, 26, 18, tzinfo=UTC),
    ) == [date(2027, 11, 26)]


def _hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file()
    }


def test_diagnostic_does_not_create_missing_runtime(tmp_path: Path) -> None:
    from atlas_finance.phase4_diagnostics import inspect_phase4

    missing = tmp_path / "absent"
    result = inspect_phase4(
        missing, as_of=date(2026, 10, 1), now=datetime(2026, 10, 2, 1, tzinfo=UTC)
    )
    assert not missing.exists()
    assert result["status"] == "blocked"
    assert "warehouse_unavailable" in result["blockers"]


def test_diagnostic_is_read_only_with_missing_position_data(tmp_path: Path) -> None:
    from test_paper_sessions import _seed_active_shadow, _write_paper_config

    from atlas_finance.paper_sessions import update_paper_sessions
    from atlas_finance.phase4_diagnostics import inspect_phase4

    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 22, tzinfo=UTC),
    )
    before = _hashes(tmp_path)
    result = inspect_phase4(
        tmp_path, as_of=date(2026, 1, 13), now=datetime(2026, 1, 13, 22, tzinfo=UTC)
    )
    assert _hashes(tmp_path) == before
    assert result["continuity"]["missing_sessions"] == 1
    assert "market_coverage_incomplete" in result["blockers"]
    assert result["investment_ready"] is False


def test_diagnostic_reports_corrupt_ledger_without_exposing_contents(tmp_path: Path) -> None:
    from atlas_finance.phase4_diagnostics import inspect_phase4

    (tmp_path / "state").mkdir()
    (tmp_path / "state/shadow_portfolio.jsonl").write_text('{"private":"hidden"}', encoding="utf-8")
    result = inspect_phase4(
        tmp_path, as_of=date(2026, 10, 1), now=datetime(2026, 10, 2, 1, tzinfo=UTC)
    )
    assert result["ledgers"]["shadow"]["chain_verified"] is False
    assert "hidden" not in str(result)


def test_status_api_is_read_only_when_installation_is_missing(tmp_path: Path) -> None:
    from atlas_finance.frontend_data import AtlasReadModel
    from atlas_finance.local_api import AtlasApiRouter

    absent = tmp_path / "absent"
    response = AtlasApiRouter(AtlasReadModel(absent)).dispatch("/api/phase4/status")
    assert response.status == 200
    assert response.payload["read_only"] is True
    assert not absent.exists()


def test_same_nav_does_not_hide_changed_position_economics(tmp_path: Path) -> None:
    import copy

    from test_paper_sessions import _seed_active_shadow, _write_paper_config

    from atlas_finance.paper_sessions import (
        PaperSessionError,
        _session_candidates,
        load_paper_session_config,
    )
    from atlas_finance.quant.forward_validation import read_forward_records
    from atlas_finance.session_continuity import _read_shadow_ledger

    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    events = _read_shadow_ledger(tmp_path / "state/shadow_portfolio.jsonl")
    recapture = copy.deepcopy(events[-1])
    recapture["payload"]["marks"][0]["price"] += 1
    forecast = read_forward_records(tmp_path / "state/quant_forward_validation.jsonl")[0]
    with pytest.raises(PaperSessionError, match="economic"):
        _session_candidates(
            [*events, recapture],
            forecast_by_id={forecast["forecast_id"]: forecast},
            config=load_paper_session_config(_write_paper_config(tmp_path / "paper.json")),
        )


def test_future_observed_price_does_not_change_diagnosis(tmp_path: Path) -> None:
    import duckdb
    from test_paper_sessions import _seed_active_shadow

    from atlas_finance.phase4_diagnostics import inspect_phase4

    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    now = datetime(2026, 1, 12, 22, tzinfo=UTC)
    before = inspect_phase4(tmp_path, as_of=date(2026, 1, 12), now=now)
    with duckdb.connect(str(tmp_path / "data/atlas.duckdb")) as connection:
        connection.execute(
            """
            INSERT INTO market_prices_eod
            SELECT * REPLACE (0.0 AS close, ? AS source_hash,
                              TIMESTAMP '2026-01-20 18:00:00' AS observed_at)
            FROM market_prices_eod WHERE symbol='AAA' AND date='2026-01-12'
        """,
            ["f" * 64],
        )
    after = inspect_phase4(tmp_path, as_of=date(2026, 1, 12), now=now)
    assert after["market"] == before["market"]
    assert after["evidence_fingerprint"] == before["evidence_fingerprint"]


def test_backfill_inside_three_day_tolerance_is_not_prospective(tmp_path: Path) -> None:
    from test_paper_sessions import _seed_active_shadow, _write_paper_config

    from atlas_finance.paper_sessions import update_paper_sessions

    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    result = update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 15, 22, tzinfo=UTC),
    )
    assert result.summary["prospective_eligible_sessions"] == 0
    assert result.sessions_appended[0]["capture_kind"] == "historical_backfill"


def test_future_cycle_is_rejected_before_creating_state(tmp_path: Path) -> None:
    from atlas_finance.phase4_pipeline import Phase4CycleError, run_phase4_cycle

    absent = tmp_path / "absent"
    with pytest.raises(Phase4CycleError, match="future"):
        run_phase4_cycle(
            absent,
            as_of=date(2026, 10, 5),
            now=datetime(2026, 10, 2, 19, tzinfo=UTC),
            shadow_config_path=Path("config/shadow_portfolio.json"),
            paper_session_config_path=Path("config/paper_sessions.json"),
            continuity_config_path=Path("config/session_continuity.json"),
            reconciliation_config_path=Path("config/paper_reconciliation.json"),
            control_config_path=Path("config/controlled_operation.json"),
            promotion_config_path=Path("config/pilot_promotion.json"),
        )
    assert not absent.exists()
