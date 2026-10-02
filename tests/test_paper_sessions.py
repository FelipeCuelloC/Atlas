from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest

from atlas_finance.control_plane import (
    RELEASE_CONFIRMATION,
    ControlPlaneError,
    evaluate_operational_controls,
    record_kill_switch_action,
)
from atlas_finance.operator_identity import (
    OWNER_BOOTSTRAP_CONFIRMATION,
    ROLE_APPROVAL_CONFIRMATION,
    LocalIdentity,
    approve_role_enrollment,
    bootstrap_owner,
    request_role_enrollment,
)
from atlas_finance.paper_reconciliation import (
    PaperReconciliationError,
    reconcile_paper_accounts,
)
from atlas_finance.paper_sessions import (
    PAPER_SESSION_POLICY,
    PaperSessionError,
    update_paper_sessions,
)
from atlas_finance.phase4_pipeline import run_phase4_cycle
from atlas_finance.promotion_gate import (
    APPROVAL_CONFIRMATION,
    evaluate_pilot_promotion,
    record_pilot_approval,
)
from atlas_finance.quant.forward_validation import (
    ForwardValidationConfig,
    commit_forward_record,
    prepare_forward_validation,
)
from atlas_finance.session_continuity import (
    SessionContinuityError,
    evaluate_session_continuity,
)
from atlas_finance.shadow_portfolio import SHADOW_POLICY, update_shadow_portfolios
from atlas_finance.storage import Warehouse

SYMBOLS = ("AAA", "BBB", "CCC")
OWNER_IDENTITY = LocalIdentity("windows", "1" * 64, "test_fixture")
RISK_IDENTITY = LocalIdentity("windows", "2" * 64, "test_fixture")


def _seed_operator_identities(runtime_root: Path) -> None:
    bootstrap_owner(
        runtime_root,
        actor_id="owner-fixture",
        confirmation=OWNER_BOOTSTRAP_CONFIRMATION,
        identity=OWNER_IDENTITY,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )
    request = request_role_enrollment(
        runtime_root,
        actor_id="risk-fixture",
        actor_role="risk_officer",
        reason="fixture independent risk identity",
        identity=RISK_IDENTITY,
        now=datetime(2026, 1, 1, 1, tzinfo=UTC),
    )
    approve_role_enrollment(
        runtime_root,
        request_id=str(request["request_id"]),
        sponsor_actor_id="owner-fixture",
        confirmation=ROLE_APPROVAL_CONFIRMATION,
        identity=OWNER_IDENTITY,
        now=datetime(2026, 1, 1, 2, tzinfo=UTC),
    )


def _write_paper_config(path: Path, **overrides: object) -> Path:
    payload: dict[str, object] = {
        "schema_version": 1,
        "policy": PAPER_SESSION_POLICY,
        "maximum_capture_lag_calendar_days": 3,
        "minimum_mature_sessions": 1,
        "minimum_mature_forecasts": 1,
    }
    payload.update(overrides)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_shadow_config(path: Path) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "policy": SHADOW_POLICY,
                "initial_notional_usd": 100_000.0,
                "entry_fee_bps": 5.0,
                "buy_slippage_bps": 2.0,
                "minimum_positions": 3,
                "maximum_position_weight": 0.35,
                "allow_short": False,
                "allow_leverage": False,
                "currency": "USD",
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_forward_record(runtime_root: Path) -> None:
    result = prepare_forward_validation(
        runtime_root / "state" / "quant_forward_validation.jsonl",
        pl.DataFrame(
            [
                {"date": date(2026, 1, 9), "symbol": symbol, "asset_return": 0.01}
                for symbol in SYMBOLS
            ]
        ),
        latest_portfolio={
            "status": "research_only",
            "decision_date": "2026-01-09",
            "positions": [
                {"symbol": "AAA", "target_weight": 0.34},
                {"symbol": "BBB", "target_weight": 0.33},
                {"symbol": "CCC", "target_weight": 0.33},
            ],
            "recommendation": None,
            "live_trading": False,
        },
        as_of=date(2026, 1, 10),
        issued_at=datetime(2026, 1, 10, 12, tzinfo=UTC),
        data_sha256="a" * 64,
        config=ForwardValidationConfig(
            schema_version=1,
            policy="research_only_append_only_no_orders",
            strategy_id="factor_momentum_low_volatility",
            horizons_sessions=(5, 10),
            entry_cost_bps=5.0,
            minimum_positions=3,
        ),
    )
    commit_forward_record(result)


def _write_prices(runtime_root: Path, market_date: date, price: float) -> None:
    warehouse = Warehouse(runtime_root / "data" / "atlas.duckdb")
    warehouse.initialize()
    observed = datetime(2026, 1, 12, 18, tzinfo=UTC)
    rows = [
        (
            symbol,
            market_date,
            price,
            price,
            price,
            price,
            price,
            1_000_000,
            0.0,
            1.0,
            "USD",
            "adjusted_and_raw",
            "fixture",
            "offline_test",
            f"https://example.invalid/{symbol}",
            f"{market_date.day * 10 + index:064x}",
            observed,
            "next_bar",
            observed,
        )
        for index, symbol in enumerate(SYMBOLS)
    ]
    with duckdb.connect(str(warehouse.path)) as connection:
        connection.executemany(
            """
            INSERT INTO market_prices_eod VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            rows,
        )


def _seed_active_shadow(runtime_root: Path, *, as_of: date) -> Path:
    _write_forward_record(runtime_root)
    _write_prices(runtime_root, date(2026, 1, 9), 100.0)
    _write_prices(runtime_root, date(2026, 1, 11), 100.0)
    _write_prices(runtime_root, date(2026, 1, 12), 110.0)
    outcome = update_shadow_portfolios(
        runtime_root,
        as_of=as_of,
        config_path=_write_shadow_config(runtime_root / "shadow.json"),
        now=datetime(2026, 1, 12, 20, tzinfo=UTC),
    )
    return outcome.artifact_dir


def test_records_only_distinct_prospective_market_sessions(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    config = _write_paper_config(tmp_path / "paper.json")

    first = update_paper_sessions(
        tmp_path, config_path=config, now=datetime(2026, 1, 12, 21, tzinfo=UTC)
    )
    second = update_paper_sessions(
        tmp_path, config_path=config, now=datetime(2026, 1, 12, 22, tzinfo=UTC)
    )

    assert first.summary["distinct_market_sessions"] == 1
    assert first.summary["prospective_eligible_sessions"] == 1
    assert first.summary["mature_forecasts"] == 1
    assert first.summary["sessions_appended"] == 1
    assert second.summary["sessions_appended"] == 0
    assert second.summary["distinct_market_sessions"] == 1


def test_late_capture_is_recorded_but_not_counted_as_mature(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 20))

    outcome = update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 20, 21, tzinfo=UTC),
    )

    assert outcome.summary["distinct_market_sessions"] == 1
    assert outcome.summary["prospective_eligible_sessions"] == 0
    assert outcome.sessions_appended[0]["capture_lag_calendar_days"] == 8
    assert outcome.sessions_appended[0]["prospective_eligible"] is False


def test_tampered_session_ledger_fails_closed(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    config = _write_paper_config(tmp_path / "paper.json")
    update_paper_sessions(tmp_path, config_path=config, now=datetime(2026, 1, 12, 21, tzinfo=UTC))
    ledger = tmp_path / "state" / "paper_sessions.jsonl"
    ledger.write_text(
        ledger.read_text(encoding="utf-8").replace('"nav_usd": 109', '"nav_usd": 999', 1),
        encoding="utf-8",
    )

    with pytest.raises(PaperSessionError, match="ledger chain"):
        update_paper_sessions(
            tmp_path, config_path=config, now=datetime(2026, 1, 12, 22, tzinfo=UTC)
        )


def test_empty_ledgers_create_honest_tracking_artifact(tmp_path: Path) -> None:
    outcome = update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 21, tzinfo=UTC),
    )

    assert outcome.summary["status"] == "empty"
    assert outcome.summary["distinct_market_sessions"] == 0
    assert outcome.summary["investment_ready"] is False
    assert outcome.summary["orders_sent"] == 0
    assert (outcome.artifact_dir / "manifest.json").is_file()


def test_session_continuity_accepts_every_post_entry_valuation(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 21, tzinfo=UTC),
    )

    outcome = evaluate_session_continuity(
        tmp_path,
        config_path=Path("config/session_continuity.json"),
        as_of=date(2026, 1, 12),
        now=datetime(2026, 1, 12, 21, 30, tzinfo=UTC),
    )

    assert outcome.summary["status"] == "continuous"
    assert outcome.summary["expected_sessions"] == 1
    assert outcome.summary["captured_eligible_sessions"] == 1
    assert outcome.summary["missing_sessions"] == 0
    assert outcome.summary["blocking_checks_passed"] is True
    assert outcome.forecasts[0]["entry_date"] == "2026-01-11"


def test_session_continuity_detects_a_missed_market_date(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 21, tzinfo=UTC),
    )
    _write_prices(tmp_path, date(2026, 1, 13), 111.0)

    outcome = evaluate_session_continuity(
        tmp_path,
        config_path=Path("config/session_continuity.json"),
        as_of=date(2026, 1, 13),
        now=datetime(2026, 1, 13, 21, tzinfo=UTC),
    )

    assert outcome.summary["status"] == "gap_detected"
    assert outcome.summary["expected_sessions"] == 2
    assert outcome.summary["captured_eligible_sessions"] == 1
    assert outcome.summary["missing_sessions"] == 1
    assert outcome.forecasts[0]["missing_dates"] == ["2026-01-13"]
    assert outcome.summary["blocking_checks_passed"] is False


def test_session_continuity_rejects_a_tampered_paper_ledger(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 21, tzinfo=UTC),
    )
    ledger = tmp_path / "state" / "paper_sessions.jsonl"
    ledger.write_text(
        ledger.read_text("utf-8").replace('"orders_sent": 0', '"orders_sent": 1', 1),
        encoding="utf-8",
    )

    with pytest.raises(SessionContinuityError, match="chain|no-order"):
        evaluate_session_continuity(
            tmp_path,
            config_path=Path("config/session_continuity.json"),
            as_of=date(2026, 1, 12),
            now=datetime(2026, 1, 12, 21, 30, tzinfo=UTC),
        )


def test_independent_reconciliation_matches_published_shadow_account(
    tmp_path: Path,
) -> None:
    shadow_dir = _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))

    outcome = reconcile_paper_accounts(
        tmp_path,
        shadow_config_path=tmp_path / "shadow.json",
        reconciliation_config_path=Path("config/paper_reconciliation.json"),
        shadow_run_id=shadow_dir.name,
        now=datetime(2026, 1, 12, 22, tzinfo=UTC),
    )

    assert outcome.summary["status"] == "reconciled"
    assert outcome.summary["events_replayed"] == 3
    assert outcome.summary["discrepancies"] == 0
    assert outcome.summary["blocking_checks_passed"] is True
    assert outcome.summary["orders_sent"] == 0


def test_independent_reconciliation_detects_published_account_mismatch(
    tmp_path: Path,
) -> None:
    shadow_dir = _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    accounts_path = shadow_dir / "accounts.json"
    accounts = json.loads(accounts_path.read_text(encoding="utf-8"))
    accounts[0]["nav_usd"] = 1.0
    accounts_path.write_text(json.dumps(accounts), encoding="utf-8")
    manifest_path = shadow_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifact_sha256"]["accounts.json"] = hashlib.sha256(
        accounts_path.read_bytes()
    ).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    outcome = reconcile_paper_accounts(
        tmp_path,
        shadow_config_path=tmp_path / "shadow.json",
        reconciliation_config_path=Path("config/paper_reconciliation.json"),
        shadow_run_id=shadow_dir.name,
        now=datetime(2026, 1, 12, 22, tzinfo=UTC),
    )

    assert outcome.summary["status"] == "failed"
    assert outcome.summary["blocking_checks_passed"] is False
    assert any(row["field"] == "nav_usd" for row in outcome.discrepancies)


def test_independent_reconciliation_rejects_a_tampered_shadow_chain(
    tmp_path: Path,
) -> None:
    shadow_dir = _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    ledger = tmp_path / "state" / "shadow_portfolio.jsonl"
    ledger.write_text(
        ledger.read_text(encoding="utf-8").replace('"orders_sent": 0', '"orders_sent": 1', 1),
        encoding="utf-8",
    )

    with pytest.raises(PaperReconciliationError, match="hash|no-broker"):
        reconcile_paper_accounts(
            tmp_path,
            shadow_config_path=tmp_path / "shadow.json",
            reconciliation_config_path=Path("config/paper_reconciliation.json"),
            shadow_run_id=shadow_dir.name,
            now=datetime(2026, 1, 12, 22, tzinfo=UTC),
        )


def _seed_reconciliation(tmp_path: Path) -> str:
    shadow_dir = _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    reconciliation = reconcile_paper_accounts(
        tmp_path,
        shadow_config_path=tmp_path / "shadow.json",
        reconciliation_config_path=Path("config/paper_reconciliation.json"),
        shadow_run_id=shadow_dir.name,
        now=datetime(2026, 1, 12, 22, tzinfo=UTC),
    )
    return reconciliation.run_id


def _seed_control_evidence(tmp_path: Path) -> tuple[str, str]:
    reconciliation_run_id = _seed_reconciliation(tmp_path)
    update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 22, 30, tzinfo=UTC),
    )
    continuity = evaluate_session_continuity(
        tmp_path,
        config_path=Path("config/session_continuity.json"),
        as_of=date(2026, 1, 12),
        now=datetime(2026, 1, 12, 22, 45, tzinfo=UTC),
    )
    return reconciliation_run_id, continuity.run_id


def test_control_plane_enforces_kill_switch_and_role_separation(tmp_path: Path) -> None:
    _seed_operator_identities(tmp_path)
    reconciliation_run_id, continuity_run_id = _seed_control_evidence(tmp_path)
    control_config = Path("config/controlled_operation.json")
    allowed = evaluate_operational_controls(
        tmp_path,
        config_path=control_config,
        as_of=date(2026, 1, 12),
        reconciliation_run_id=reconciliation_run_id,
        continuity_run_id=continuity_run_id,
        now=datetime(2026, 1, 12, 23, tzinfo=UTC),
    )
    assert allowed.summary["paper_operation_permitted"] is True
    assert allowed.summary["live_execution_enabled"] is False

    record_kill_switch_action(
        tmp_path,
        action="engage_paper_kill_switch",
        actor_id="ops-fixture",
        actor_role="operations_officer",
        reason="fixture emergency stop",
        now=datetime(2026, 1, 12, 23, 1, tzinfo=UTC),
    )
    blocked = evaluate_operational_controls(
        tmp_path,
        config_path=control_config,
        as_of=date(2026, 1, 12),
        reconciliation_run_id=reconciliation_run_id,
        continuity_run_id=continuity_run_id,
        now=datetime(2026, 1, 12, 23, 2, tzinfo=UTC),
    )
    assert blocked.summary["status"] == "blocked"
    assert blocked.summary["paper_kill_switch_engaged"] is True

    with pytest.raises(ControlPlaneError, match="risk officer"):
        record_kill_switch_action(
            tmp_path,
            action="release_paper_kill_switch",
            actor_id="research-fixture",
            actor_role="researcher",
            reason="fixture unauthorized release",
            confirmation=RELEASE_CONFIRMATION,
            now=datetime(2026, 1, 12, 23, 3, tzinfo=UTC),
        )
    record_kill_switch_action(
        tmp_path,
        action="release_paper_kill_switch",
        actor_id="risk-fixture",
        actor_role="risk_officer",
        reason="fixture reviewed release",
        confirmation=RELEASE_CONFIRMATION,
        identity=RISK_IDENTITY,
        now=datetime(2026, 1, 12, 23, 4, tzinfo=UTC),
    )


def test_control_plane_blocks_a_hard_position_limit(tmp_path: Path) -> None:
    reconciliation_run_id, continuity_run_id = _seed_control_evidence(tmp_path)
    payload = json.loads(Path("config/controlled_operation.json").read_text("utf-8"))
    payload["maximum_position_weight"] = 0.30
    config_path = tmp_path / "strict-controls.json"
    config_path.write_text(json.dumps(payload), encoding="utf-8")

    outcome = evaluate_operational_controls(
        tmp_path,
        config_path=config_path,
        as_of=date(2026, 1, 12),
        reconciliation_run_id=reconciliation_run_id,
        continuity_run_id=continuity_run_id,
        now=datetime(2026, 1, 12, 23, tzinfo=UTC),
    )

    assert outcome.summary["paper_operation_permitted"] is False
    assert outcome.summary["live_trading"] is False
    assert any(row["code"] == "position_weight_limit" for row in outcome.breaches)


def test_control_plane_blocks_a_detected_session_continuity_gap(tmp_path: Path) -> None:
    reconciliation_run_id = _seed_reconciliation(tmp_path)
    update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 22, 30, tzinfo=UTC),
    )
    _write_prices(tmp_path, date(2026, 1, 13), 111.0)
    continuity = evaluate_session_continuity(
        tmp_path,
        config_path=Path("config/session_continuity.json"),
        as_of=date(2026, 1, 13),
        now=datetime(2026, 1, 13, 22, 45, tzinfo=UTC),
    )

    outcome = evaluate_operational_controls(
        tmp_path,
        config_path=Path("config/controlled_operation.json"),
        as_of=date(2026, 1, 13),
        reconciliation_run_id=reconciliation_run_id,
        continuity_run_id=continuity.run_id,
        now=datetime(2026, 1, 13, 23, tzinfo=UTC),
    )

    assert outcome.summary["session_continuity_passed"] is False
    assert outcome.summary["paper_operation_permitted"] is False
    assert any(row["code"] == "session_continuity_gap" for row in outcome.breaches)


def test_control_plane_rejects_a_stale_green_continuity_artifact(tmp_path: Path) -> None:
    reconciliation_run_id, continuity_run_id = _seed_control_evidence(tmp_path)
    _write_prices(tmp_path, date(2026, 1, 13), 111.0)
    update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 13),
        config_path=tmp_path / "shadow.json",
        now=datetime(2026, 1, 13, 20, tzinfo=UTC),
    )
    update_paper_sessions(
        tmp_path,
        config_path=tmp_path / "paper.json",
        now=datetime(2026, 1, 13, 21, tzinfo=UTC),
    )

    outcome = evaluate_operational_controls(
        tmp_path,
        config_path=Path("config/controlled_operation.json"),
        as_of=date(2026, 1, 13),
        reconciliation_run_id=reconciliation_run_id,
        continuity_run_id=continuity_run_id,
        now=datetime(2026, 1, 13, 23, tzinfo=UTC),
    )

    assert outcome.summary["session_continuity_evidence_current"] is False
    assert outcome.summary["paper_operation_permitted"] is False
    assert any(row["code"] == "session_continuity_stale" for row in outcome.breaches)


def test_control_config_cannot_enable_broker_or_live_execution(tmp_path: Path) -> None:
    payload = json.loads(Path("config/controlled_operation.json").read_text("utf-8"))
    payload["live_execution_enabled"] = True
    path = tmp_path / "unsafe-controls.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ControlPlaneError, match="live execution are forbidden"):
        evaluate_operational_controls(
            tmp_path,
            config_path=path,
            as_of=date(2026, 1, 12),
            now=datetime(2026, 1, 12, 23, tzinfo=UTC),
        )


def _write_test_quant_artifact(tmp_path: Path, forecast_id: str) -> str:
    run_id = "quant-20260112T230000000000Z-fixture"
    directory = tmp_path / "artifacts" / "quant" / run_id
    directory.mkdir(parents=True)
    evaluation = directory / "forward_evaluations.csv"
    evaluation.write_text(
        "forecast_id,horizon_sessions,status,sessions_available,sessions_required\n"
        f"{forecast_id},5,complete,5,5\n",
        encoding="utf-8",
    )
    (directory / "manifest.json").write_text(
        json.dumps(
            {
                "artifact_sha256": {
                    evaluation.name: hashlib.sha256(evaluation.read_bytes()).hexdigest()
                }
            }
        ),
        encoding="utf-8",
    )
    return run_id


def _write_test_promotion_config(tmp_path: Path) -> Path:
    payload = json.loads(Path("config/pilot_promotion.json").read_text("utf-8"))
    payload.update(
        {
            "minimum_eligible_sessions_per_forecast": 1,
            "minimum_mature_forecasts": 1,
            "minimum_complete_forward_evaluations": 1,
            "minimum_forward_horizon_sessions": 5,
            "minimum_observation_span_calendar_days": 0,
        }
    )
    path = tmp_path / "promotion.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_promotion_gate_requires_sustained_evidence_and_distinct_human_approvals(
    tmp_path: Path,
) -> None:
    _seed_operator_identities(tmp_path)
    reconciliation_run_id = _seed_reconciliation(tmp_path)
    paper = update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 22, 30, tzinfo=UTC),
    )
    continuity = evaluate_session_continuity(
        tmp_path,
        config_path=Path("config/session_continuity.json"),
        as_of=date(2026, 1, 12),
        now=datetime(2026, 1, 12, 22, 45, tzinfo=UTC),
    )
    forecast_id = str(paper.sessions_appended[0]["forecast_id"])
    control = evaluate_operational_controls(
        tmp_path,
        config_path=Path("config/controlled_operation.json"),
        as_of=date(2026, 1, 12),
        reconciliation_run_id=reconciliation_run_id,
        continuity_run_id=continuity.run_id,
        now=datetime(2026, 1, 12, 23, tzinfo=UTC),
    )
    quant_run_id = _write_test_quant_artifact(tmp_path, forecast_id)
    promotion_config = _write_test_promotion_config(tmp_path)

    first = evaluate_pilot_promotion(
        tmp_path,
        config_path=promotion_config,
        as_of=date(2026, 1, 12),
        reconciliation_run_id=reconciliation_run_id,
        control_run_id=control.run_id,
        continuity_run_id=continuity.run_id,
        quant_run_id=quant_run_id,
        now=datetime(2026, 1, 12, 23, 10, tzinfo=UTC),
    )
    assert first.summary["evidence_ready"] is True
    assert first.summary["status"] == "awaiting_human_approvals"
    assert first.summary["pilot_authorized"] is False

    fingerprint = str(first.summary["evidence_fingerprint"])
    record_pilot_approval(
        tmp_path,
        evidence_fingerprint=fingerprint,
        actor_id="owner-fixture",
        actor_role="owner",
        decision="approve",
        reason="fixture owner reviewed the bounded evidence",
        confirmation=APPROVAL_CONFIRMATION,
        identity=OWNER_IDENTITY,
        now=datetime(2026, 1, 12, 23, 11, tzinfo=UTC),
    )
    record_pilot_approval(
        tmp_path,
        evidence_fingerprint=fingerprint,
        actor_id="risk-fixture",
        actor_role="risk_officer",
        decision="approve",
        reason="fixture risk officer reviewed every hard limit",
        confirmation=APPROVAL_CONFIRMATION,
        identity=RISK_IDENTITY,
        now=datetime(2026, 1, 12, 23, 12, tzinfo=UTC),
    )
    reviewed = evaluate_pilot_promotion(
        tmp_path,
        config_path=promotion_config,
        as_of=date(2026, 1, 12),
        reconciliation_run_id=reconciliation_run_id,
        control_run_id=control.run_id,
        continuity_run_id=continuity.run_id,
        quant_run_id=quant_run_id,
        now=datetime(2026, 1, 12, 23, 13, tzinfo=UTC),
    )

    assert reviewed.summary["pilot_review_ready"] is True
    assert reviewed.summary["status"] == "review_ready_execution_disabled"
    assert reviewed.summary["automatic_promotion"] is False
    assert reviewed.summary["pilot_authorized"] is False
    assert reviewed.summary["orders_sent"] == 0

    assert reviewed.summary["evidence_fingerprint"] == fingerprint
    latest_shadow = sorted((tmp_path / "artifacts" / "shadow").iterdir())[-1]
    repeated_reconciliation = reconcile_paper_accounts(
        tmp_path,
        shadow_config_path=tmp_path / "shadow.json",
        reconciliation_config_path=Path("config/paper_reconciliation.json"),
        shadow_run_id=latest_shadow.name,
        now=datetime(2026, 1, 12, 23, 14, tzinfo=UTC),
    )
    repeated_controls = evaluate_operational_controls(
        tmp_path,
        config_path=Path("config/controlled_operation.json"),
        as_of=date(2026, 1, 12),
        reconciliation_run_id=repeated_reconciliation.run_id,
        continuity_run_id=continuity.run_id,
        now=datetime(2026, 1, 12, 23, 15, tzinfo=UTC),
    )
    repeated_gate = evaluate_pilot_promotion(
        tmp_path,
        config_path=promotion_config,
        as_of=date(2026, 1, 12),
        reconciliation_run_id=repeated_reconciliation.run_id,
        control_run_id=repeated_controls.run_id,
        continuity_run_id=continuity.run_id,
        quant_run_id=quant_run_id,
        now=datetime(2026, 1, 12, 23, 16, tzinfo=UTC),
    )
    assert repeated_gate.summary["evidence_fingerprint"] == fingerprint
    assert repeated_gate.summary["pilot_review_ready"] is True


def test_real_promotion_policy_does_not_mistake_one_session_for_maturity(
    tmp_path: Path,
) -> None:
    reconciliation_run_id = _seed_reconciliation(tmp_path)
    paper = update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 22, 30, tzinfo=UTC),
    )
    continuity = evaluate_session_continuity(
        tmp_path,
        config_path=Path("config/session_continuity.json"),
        as_of=date(2026, 1, 12),
        now=datetime(2026, 1, 12, 22, 45, tzinfo=UTC),
    )
    control = evaluate_operational_controls(
        tmp_path,
        config_path=Path("config/controlled_operation.json"),
        as_of=date(2026, 1, 12),
        reconciliation_run_id=reconciliation_run_id,
        continuity_run_id=continuity.run_id,
        now=datetime(2026, 1, 12, 23, tzinfo=UTC),
    )
    quant_run_id = _write_test_quant_artifact(
        tmp_path, str(paper.sessions_appended[0]["forecast_id"])
    )

    outcome = evaluate_pilot_promotion(
        tmp_path,
        config_path=Path("config/pilot_promotion.json"),
        as_of=date(2026, 1, 12),
        reconciliation_run_id=reconciliation_run_id,
        control_run_id=control.run_id,
        continuity_run_id=continuity.run_id,
        quant_run_id=quant_run_id,
        now=datetime(2026, 1, 12, 23, 10, tzinfo=UTC),
    )

    assert outcome.summary["status"] == "collecting_evidence"
    assert outcome.summary["mature_forecasts"] == 0
    assert outcome.summary["pilot_review_ready"] is False


def test_phase4_cycle_seals_every_controlled_component_without_orders(
    tmp_path: Path,
) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    forward_record = json.loads(
        (tmp_path / "state" / "quant_forward_validation.jsonl").read_text("utf-8").splitlines()[0]
    )
    quant_run_id = _write_test_quant_artifact(tmp_path, str(forward_record["forecast_id"]))

    outcome = run_phase4_cycle(
        tmp_path,
        as_of=date(2026, 1, 12),
        shadow_config_path=tmp_path / "shadow.json",
        paper_session_config_path=_write_paper_config(tmp_path / "paper.json"),
        continuity_config_path=Path("config/session_continuity.json"),
        reconciliation_config_path=Path("config/paper_reconciliation.json"),
        control_config_path=Path("config/controlled_operation.json"),
        promotion_config_path=Path("config/pilot_promotion.json"),
        quant_run_id=quant_run_id,
        now=datetime(2026, 1, 12, 23, 30, tzinfo=UTC),
    )

    assert outcome.summary["status"] == "collecting_evidence"
    assert outcome.summary["session_continuity_passed"] is True
    assert outcome.summary["missing_paper_sessions"] == 0
    assert outcome.summary["reconciliation_passed"] is True
    assert outcome.summary["paper_operation_permitted"] is True
    assert outcome.summary["pilot_authorized"] is False
    assert outcome.summary["live_execution_enabled"] is False
    assert outcome.summary["orders_sent"] == 0
    components = json.loads((outcome.artifact_dir / "components.json").read_text("utf-8"))
    assert str(components["continuity_run_id"]).startswith("continuity-")
    assert (outcome.artifact_dir / "manifest.json").is_file()

    ledgers = [
        tmp_path / "state" / name for name in ("shadow_portfolio.jsonl", "paper_sessions.jsonl")
    ]
    before = {path: path.read_bytes() for path in ledgers}
    repeated = run_phase4_cycle(
        tmp_path,
        as_of=date(2026, 1, 12),
        shadow_config_path=tmp_path / "shadow.json",
        paper_session_config_path=tmp_path / "paper.json",
        continuity_config_path=Path("config/session_continuity.json"),
        reconciliation_config_path=Path("config/paper_reconciliation.json"),
        control_config_path=Path("config/controlled_operation.json"),
        promotion_config_path=Path("config/pilot_promotion.json"),
        quant_run_id=quant_run_id,
        now=datetime(2026, 1, 12, 23, 31, tzinfo=UTC),
    )
    assert repeated.run_id != outcome.run_id
    assert {path: path.read_bytes() for path in ledgers} == before


def test_recapture_preserves_first_paper_record_and_audits_provenance(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    config = _write_paper_config(tmp_path / "paper.json")
    update_paper_sessions(tmp_path, config_path=config, now=datetime(2026, 1, 12, 22, tzinfo=UTC))
    path = tmp_path / "state/paper_sessions.jsonl"
    original = path.read_bytes()
    update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 13),
        config_path=tmp_path / "shadow.json",
        now=datetime(2026, 1, 13, 22, tzinfo=UTC),
    )
    outcome = update_paper_sessions(
        tmp_path,
        config_path=config,
        now=datetime(2026, 1, 13, 23, tzinfo=UTC),
    )
    assert path.read_bytes() == original
    assert outcome.summary["recaptures"] == 1
    assert (outcome.artifact_dir / "recaptures.json").is_file()


def test_entry_date_is_never_a_paper_session(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 11))
    outcome = update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 22, tzinfo=UTC),
    )
    assert outcome.summary["distinct_market_sessions"] == 0
    assert outcome.summary["prospective_eligible_sessions"] == 0


def test_historical_conversion_cannot_claim_timely_capture(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    outcome = update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 2, 2, 22, tzinfo=UTC),
    )
    assert outcome.summary["prospective_eligible_sessions"] == 0
    assert outcome.sessions_appended[0]["capture_lag_calendar_days"] == 21


def test_continuity_detects_a_day_with_no_ingestion_for_any_symbol(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    update_paper_sessions(
        tmp_path,
        config_path=_write_paper_config(tmp_path / "paper.json"),
        now=datetime(2026, 1, 12, 22, tzinfo=UTC),
    )
    outcome = evaluate_session_continuity(
        tmp_path,
        config_path=Path("config/session_continuity.json"),
        as_of=date(2026, 1, 13),
        now=datetime(2026, 1, 13, 22, tzinfo=UTC),
    )
    assert outcome.summary["blocking_checks_passed"] is False
    assert outcome.forecasts[0]["no_ingestion_dates"] == ["2026-01-13"]


def test_changed_economics_on_recapture_fails_without_writing(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    config = _write_paper_config(tmp_path / "paper.json")
    update_paper_sessions(tmp_path, config_path=config, now=datetime(2026, 1, 12, 22, tzinfo=UTC))
    path = tmp_path / "state/paper_sessions.jsonl"
    original = path.read_bytes()
    with duckdb.connect(str(tmp_path / "data/atlas.duckdb")) as connection:
        connection.execute(
            "UPDATE market_prices_eod SET close=120, adjusted_close=120 WHERE date='2026-01-12'"
        )
    update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 13),
        config_path=tmp_path / "shadow.json",
        now=datetime(2026, 1, 13, 22, tzinfo=UTC),
    )
    with pytest.raises(PaperSessionError, match="economic"):
        update_paper_sessions(
            tmp_path, config_path=config, now=datetime(2026, 1, 13, 23, tzinfo=UTC)
        )
    assert path.read_bytes() == original
