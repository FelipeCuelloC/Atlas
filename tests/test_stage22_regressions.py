from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest


@pytest.mark.parametrize("stale_kind", ["shadow_tip", "market_fingerprint", "current"])
def test_promotion_requires_current_same_day_evidence(
    tmp_path: Path, monkeypatch, stale_kind: str
) -> None:
    import atlas_finance.phase4_diagnostics as diagnostics
    import atlas_finance.promotion_gate as gate
    import atlas_finance.session_continuity as continuity_module

    config = replace(
        gate.load_promotion_config(Path("config/pilot_promotion.json")),
        minimum_eligible_sessions_per_forecast=1,
        minimum_mature_forecasts=1,
        minimum_complete_forward_evaluations=1,
        minimum_observation_span_calendar_days=0,
    )
    current_tip = "NEW" if stale_kind == "shadow_tip" else "OLD"
    current_market = "NEW_MARKET" if stale_kind == "market_fingerprint" else "OLD_MARKET"
    sessions = [dict(forecast_id="f", market_date="2026-10-02", prospective_eligible=True)]
    market = dict(status="complete", positions=[], required_market_date="2026-10-02")
    old_continuity = dict(
        blocking_checks_passed=True,
        expected_sessions=1,
        captured_eligible_sessions=1,
        missing_sessions=0,
        capture_rate=1,
        session_ledger_tip="PAPER",
        shadow_ledger_tip="OLD",
        as_of="2026-10-02",
        market_fingerprint="OLD_MARKET",
    )
    summaries = {
        "paper_reconciliation": dict(
            shadow_event_tip="OLD",
            source_shadow_as_of="2026-10-02",
            blocking_checks_passed=True,
            discrepancies=[],
        ),
        "session_continuity": old_continuity,
        "control_plane": dict(
            as_of="2026-10-02",
            paper_operation_permitted=True,
            hard_limits_passed=True,
            paper_kill_switch_engaged=False,
            breaches=[],
            active_accounts=1,
            aggregate_notional_usd=100000,
            shadow_event_tip="OLD",
            session_ledger_tip="PAPER",
            market_fingerprint="OLD_MARKET",
            market_data=market,
            control_events=0,
            operator_identity={"ledger_events": 0},
            source_continuity_run_id="session_continuity",
            source_reconciliation_run_id="paper_reconciliation",
        ),
    }
    monkeypatch.setattr(gate, "load_promotion_config", lambda _: config)
    monkeypatch.setattr(
        gate,
        "operator_identity_status",
        lambda _: dict(
            status="ready", roles={}, ledger_events=0, roles_ready_for_pilot_review=True
        ),
    )
    monkeypatch.setattr(gate, "_read_session_ledger", lambda _: (sessions, "PAPER"))
    monkeypatch.setattr(gate, "_select_artifact", lambda parent, **kwargs: parent)
    monkeypatch.setattr(
        gate, "_read_verified_json", lambda directory, filename: summaries[directory.name]
    )
    monkeypatch.setattr(
        gate,
        "_read_verified_csv",
        lambda *args: [dict(status="complete", forecast_id="f", horizon_sessions=63)],
    )
    monkeypatch.setattr(
        continuity_module,
        "_read_shadow_ledger",
        lambda _: [
            dict(event_type="entry_simulated", forecast_id="f", occurred_as_of="2026-10-01"),
            dict(event_type="valuation", event_hash=current_tip),
        ],
    )
    monkeypatch.setattr(
        continuity_module,
        "inspect_session_continuity",
        lambda *args, **kwargs: (
            {
                **old_continuity,
                "shadow_ledger_tip": current_tip,
                "market_fingerprint": current_market,
            },
            [],
        ),
    )
    monkeypatch.setattr(
        diagnostics,
        "inspect_position_market",
        lambda *args, **kwargs: market,
    )
    monkeypatch.setattr(gate, "_read_approval_ledger", lambda _: [])
    try:
        outcome = gate.evaluate_pilot_promotion(
            tmp_path,
            config_path=Path("config/pilot_promotion.json"),
            as_of=date(2026, 10, 2),
            now=datetime(2026, 10, 2, 22, tzinfo=UTC),
        )
    except gate.PromotionGateError as exc:
        assert stale_kind != "current"
        assert "stale" in str(exc) or "current" in str(exc)
        return
    assert outcome.summary["evidence_ready"] is (stale_kind == "current")


def test_preclose_price_does_not_create_due_session(tmp_path: Path, monkeypatch) -> None:
    import atlas_finance.session_continuity as continuity

    monkeypatch.setattr(
        continuity,
        "read_forward_records",
        lambda _: [dict(forecast_id="f", issued_as_of="2026-10-01", holdings=[dict(symbol="AAA")])],
    )
    monkeypatch.setattr(
        continuity,
        "_read_shadow_ledger",
        lambda _: [
            dict(
                event_type="entry_simulated",
                forecast_id="f",
                occurred_as_of="2026-10-01",
                event_hash="S",
            )
        ],
    )
    monkeypatch.setattr(continuity, "_read_session_ledger", lambda _: [])
    monkeypatch.setattr(
        continuity.Warehouse,
        "load_market_prices",
        lambda *args, **kwargs: pl.DataFrame([dict(date=date(2026, 10, 2), source_hash="h")]),
    )
    (tmp_path / "data").mkdir()
    (tmp_path / "data/atlas.duckdb").touch()
    summary, forecasts = continuity.inspect_session_continuity(
        tmp_path,
        config_path=Path("config/session_continuity.json"),
        as_of=date(2026, 10, 2),
        now=datetime(2026, 10, 2, 19, tzinfo=UTC),
    )
    assert forecasts[0]["expected_dates"] == []
    assert summary["missing_sessions"] == 0
    assert summary["blocking_checks_passed"] is True


def test_append_preserves_valid_ledger_without_final_newline(tmp_path: Path) -> None:
    from atlas_finance.ledger_io import append_chained_records

    path = tmp_path / "ledger.jsonl"
    original = b'{ "hash": "old" }'
    path.write_bytes(original)

    def reader(target: Path):
        return [json.loads(line) for line in target.read_text("utf-8").splitlines()]

    append_chained_records(
        path,
        previous=[{"hash": "old"}],
        appended=[{"hash": "new"}],
        reader=reader,
        hash_key="hash",
        error_type=RuntimeError,
    )
    assert path.read_bytes().startswith(original)
    assert reader(path) == [{"hash": "old"}, {"hash": "new"}]


def test_maturity_excludes_legacy_entry_session(tmp_path: Path, monkeypatch) -> None:
    import atlas_finance.paper_sessions as paper

    config = replace(
        paper.load_paper_session_config(Path("config/paper_sessions.json")),
        minimum_mature_sessions=2,
        minimum_mature_forecasts=1,
    )
    sessions = [
        dict(
            account_id="a",
            forecast_id="f",
            market_date=day,
            prospective_eligible=True,
            capture_lag_calendar_days=0,
            record_hash=str(index),
        )
        for index, day in enumerate(["2026-10-01", "2026-10-02"])
    ]
    monkeypatch.setattr(paper, "load_paper_session_config", lambda _: config)
    monkeypatch.setattr(paper, "read_forward_records", lambda _: [dict(forecast_id="f")])
    monkeypatch.setattr(
        paper,
        "_read_shadow_ledger",
        lambda _: [
            dict(
                event_type="entry_simulated",
                event_id="entry",
                forecast_id="f",
                occurred_as_of="2026-10-01",
            )
        ],
    )
    monkeypatch.setattr(paper, "_read_session_ledger", lambda _: sessions)
    monkeypatch.setattr(paper, "_session_candidates", lambda *args, **kwargs: [])
    result = paper.update_paper_sessions(
        tmp_path,
        config_path=Path("config/paper_sessions.json"),
        now=datetime(2026, 10, 2, 22, tzinfo=UTC),
    )
    assert result.summary["prospective_eligible_sessions"] == 1
    assert result.summary["excluded_entry_sessions"] == 1
    assert result.summary["mature_forecasts"] == 0


def test_diagnostic_marks_control_event_changes_stale(tmp_path: Path) -> None:
    import hashlib

    from atlas_finance.phase4_diagnostics import inspect_operational_artifacts

    market = {"status": "complete"}
    summaries = {
        "session_continuity": dict(
            as_of="2026-10-02",
            shadow_ledger_tip="S",
            session_ledger_tip="P",
            market_fingerprint="M",
        ),
        "paper_reconciliation": dict(source_shadow_as_of="2026-10-02", shadow_event_tip="S"),
        "control_plane": dict(
            as_of="2026-10-02",
            shadow_event_tip="S",
            session_ledger_tip="P",
            market_data=market,
            market_fingerprint="M",
            operator_identity={"ledger_events": 0},
            source_continuity_run_id="run",
            source_reconciliation_run_id="run",
            control_events=0,
        ),
        "promotion_gate": dict(
            as_of="2026-10-02",
            shadow_event_tip="S",
            session_ledger_tip="P",
            operator_identity_events=0,
            source_continuity_run_id="run",
            source_reconciliation_run_id="run",
            source_control_run_id="run",
            evidence_fingerprint="F",
        ),
    }
    for family, summary in summaries.items():
        directory = tmp_path / "artifacts" / family / "run"
        directory.mkdir(parents=True)
        body = json.dumps(summary).encode("utf-8")
        (directory / "summary.json").write_bytes(body)
        (directory / "manifest.json").write_text(
            json.dumps({"artifact_sha256": {"summary.json": hashlib.sha256(body).hexdigest()}}),
            encoding="utf-8",
        )
    ledgers = {
        "shadow": {"tip": "S"},
        "paper": {"tip": "P"},
        "identity": {"records": 0},
        "controls": {"records": 0, "tip": None},
    }

    def inspect():
        return {
            row["component"]: row
            for row in inspect_operational_artifacts(
                tmp_path,
                ledgers,
                as_of=date(2026, 10, 2),
                market=market,
                continuity={"market_fingerprint": "M"},
            )
        }

    initial = inspect()
    assert all(row["current"] for row in initial.values())
    # Engage and release change evidence even when the final switch state is unchanged.
    ledgers["controls"] = {"records": 2, "tip": "NEW"}
    changed = inspect()
    assert changed["session_continuity"]["current"] is True
    assert changed["paper_reconciliation"]["current"] is True
    assert changed["control_plane"]["current"] is False
    assert changed["promotion_gate"]["current"] is False
