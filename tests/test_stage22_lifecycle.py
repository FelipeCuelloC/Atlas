from __future__ import annotations

import json
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from test_paper_sessions import (
    OWNER_IDENTITY,
    RISK_IDENTITY,
    _seed_active_shadow,
    _write_forward_record,
    _write_paper_config,
)
from test_shadow_portfolio import _write_config

from atlas_finance.forward_quarantine import (
    QUARANTINE_CONFIRMATION,
    QUARANTINE_LEDGER,
    ForwardQuarantineError,
    quarantine_candidates,
    quarantine_invalid_forecasts,
)
from atlas_finance.operator_identity import OWNER_BOOTSTRAP_CONFIRMATION, bootstrap_owner
from atlas_finance.paper_lifecycle import (
    RETIREMENT_CONFIRMATION,
    LifecycleConfig,
    PaperLifecycleError,
    account_closures,
    planned_closure,
    retire_paper_accounts,
)
from atlas_finance.shadow_portfolio import (
    ShadowPortfolioError,
    _load_event_ledger,
    load_shadow_portfolio_config,
    reconcile_shadow_events,
    update_shadow_portfolios,
)

NOW = datetime(2026, 1, 12, 22, tzinfo=UTC)
FORWARD = "state/quant_forward_validation.jsonl"
SHADOW = "state/shadow_portfolio.jsonl"


def _owner(runtime_root: Path) -> None:
    bootstrap_owner(
        runtime_root,
        actor_id="owner-fixture",
        confirmation=OWNER_BOOTSTRAP_CONFIRMATION,
        identity=OWNER_IDENTITY,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _quarantine(runtime_root: Path, config: Path, **overrides: object) -> dict[str, object]:
    arguments: dict[str, object] = {
        "shadow_config_path": config,
        "actor_id": "owner-fixture",
        "reason": "exceeds the paper position cap",
        "confirmation": QUARANTINE_CONFIRMATION,
        "identity": OWNER_IDENTITY,
        "now": NOW,
    }
    arguments.update(overrides)
    return quarantine_invalid_forecasts(runtime_root, **arguments)


def _strict_config(tmp_path: Path) -> Path:
    # The fixture forecast holds 0.34, so a 0.30 cap makes it a sealed offender.
    return _write_config(tmp_path / "shadow.json", maximum_position_weight=0.30)


def _retire(runtime_root: Path, forecast_id: str, **overrides: object) -> dict[str, object]:
    arguments: dict[str, object] = {
        "forecast_ids": [forecast_id],
        "shadow_config_path": runtime_root / "shadow.json",
        "actor_id": "owner-fixture",
        "reason": "continuity broken beyond repair",
        "confirmation": RETIREMENT_CONFIRMATION,
        "as_of": date(2026, 1, 12),
        "identity": OWNER_IDENTITY,
        "now": NOW,
    }
    arguments.update(overrides)
    return retire_paper_accounts(runtime_root, **arguments)


def _forecast_id(runtime_root: Path) -> str:
    first_line = (runtime_root / FORWARD).read_text("utf-8").splitlines()[0]
    return str(json.loads(first_line)["forecast_id"])


def test_quarantine_is_owner_signed_idempotent_and_never_rewrites_forward(
    tmp_path: Path,
) -> None:
    _write_forward_record(tmp_path)
    config = _strict_config(tmp_path)
    before = (tmp_path / FORWARD).read_bytes()

    assert len(quarantine_candidates(tmp_path, shadow_config_path=config)) == 1
    with pytest.raises(ForwardQuarantineError, match="owner"):
        _quarantine(tmp_path, config)
    _owner(tmp_path)
    with pytest.raises(ForwardQuarantineError, match="confirmed"):
        _quarantine(tmp_path, config, confirmation="yes")
    with pytest.raises(ForwardQuarantineError, match="owner"):
        _quarantine(tmp_path, config, identity=RISK_IDENTITY)

    first = _quarantine(tmp_path, config)
    second = _quarantine(tmp_path, config)

    assert first["status"] == "quarantined" and first["forecasts_quarantined"] == 1
    assert second["status"] == "nothing_to_quarantine"
    assert (tmp_path / FORWARD).read_bytes() == before
    assert len((tmp_path / "state" / QUARANTINE_LEDGER).read_text("utf-8").splitlines()) == 1
    assert first["orders_sent"] == 0 and first["live_trading"] is False


def test_a_valid_forecast_cannot_be_quarantined(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    _owner(tmp_path)
    config = _write_config(tmp_path / "shadow.json")

    result = _quarantine(tmp_path, config)

    assert result["status"] == "nothing_to_quarantine"
    assert not (tmp_path / "state" / QUARANTINE_LEDGER).exists()


def test_shadow_skips_quarantined_forecast_and_still_fails_on_others(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data/atlas.duckdb").touch()
    config = _strict_config(tmp_path)
    with pytest.raises(ShadowPortfolioError, match="weight limit"):
        update_shadow_portfolios(tmp_path, as_of=date(2026, 1, 12), config_path=config, now=NOW)
    _owner(tmp_path)
    _quarantine(tmp_path, config)

    outcome = update_shadow_portfolios(
        tmp_path, as_of=date(2026, 1, 12), config_path=config, now=NOW
    )

    assert outcome.payload["quarantined_forecasts"] == 1
    assert outcome.payload["accounts"] == 0
    assert outcome.events_appended == ()


def test_tampered_quarantine_ledger_fails_closed(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data/atlas.duckdb").touch()
    config = _strict_config(tmp_path)
    _owner(tmp_path)
    _quarantine(tmp_path, config)
    ledger = tmp_path / "state" / QUARANTINE_LEDGER
    ledger.write_text(ledger.read_text("utf-8").replace("0.3", "0.9"), encoding="utf-8")

    with pytest.raises(ShadowPortfolioError, match="quarantine"):
        update_shadow_portfolios(tmp_path, as_of=date(2026, 1, 12), config_path=config, now=NOW)


def test_diagnosis_shows_quarantine_instead_of_blocking(tmp_path: Path, monkeypatch) -> None:
    import atlas_finance.phase4_diagnostics as diagnostics

    _write_forward_record(tmp_path)
    config = _strict_config(tmp_path)
    _owner(tmp_path)
    _quarantine(tmp_path, config)
    strict = load_shadow_portfolio_config(config)
    monkeypatch.setattr(diagnostics, "load_shadow_portfolio_config", lambda _: strict)

    result = diagnostics.inspect_phase4(tmp_path, as_of=date(2026, 1, 12), now=NOW)

    assert "shadow_policy_violation" not in result["blockers"]
    assert result["rejected_forecasts"] == []
    assert len(result["quarantined_forecasts"]) == 1
    assert result["ledgers"]["quarantine"]["chain_verified"] is True


def test_owner_retirement_closes_the_account_without_rewriting_history(tmp_path: Path) -> None:
    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    forecast_id = _forecast_id(tmp_path)
    before = (tmp_path / SHADOW).read_bytes()
    _owner(tmp_path)

    with pytest.raises(PaperLifecycleError, match="owner"):
        _retire(tmp_path, forecast_id, identity=RISK_IDENTITY)
    with pytest.raises(PaperLifecycleError, match="confirmed"):
        _retire(tmp_path, forecast_id, confirmation="yes")
    with pytest.raises(PaperLifecycleError, match="no paper account"):
        _retire(tmp_path, "forward-unknown")
    first = _retire(tmp_path, forecast_id)
    second = _retire(tmp_path, forecast_id)

    after = (tmp_path / SHADOW).read_bytes()
    events = _load_event_ledger(tmp_path / SHADOW)
    accounts = reconcile_shadow_events(
        events, config=load_shadow_portfolio_config(tmp_path / "shadow.json")
    )
    assert first["accounts_retired"] == 1 and second["status"] == "nothing_to_retire"
    assert after.startswith(before)
    assert accounts[0]["status"] == "closed"
    assert accounts[0]["close_reason"] == "retired_by_owner"
    assert account_closures(events)[forecast_id]["counts_toward_gate"] is False


def test_retired_account_is_not_valued_again_and_reconciles_independently(
    tmp_path: Path,
) -> None:
    from test_paper_sessions import _write_prices

    from atlas_finance.paper_reconciliation import reconcile_paper_accounts

    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    _owner(tmp_path)
    _retire(tmp_path, _forecast_id(tmp_path))
    _write_prices(tmp_path, date(2026, 1, 13), 120.0)

    outcome = update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 13),
        config_path=tmp_path / "shadow.json",
        now=datetime(2026, 1, 13, 22, tzinfo=UTC),
    )
    reconciliation_config = tmp_path / "reconciliation.json"
    shutil.copy(Path("config/paper_reconciliation.json"), reconciliation_config)
    reconciliation = reconcile_paper_accounts(
        tmp_path,
        shadow_config_path=tmp_path / "shadow.json",
        reconciliation_config_path=reconciliation_config,
        shadow_run_id=outcome.run_id,
        now=datetime(2026, 1, 13, 22, tzinfo=UTC),
    )

    assert outcome.events_appended == ()
    assert outcome.payload["closed_accounts"] == 1 and outcome.payload["active_accounts"] == 0
    assert reconciliation.summary["blocking_checks_passed"] is True


def test_retired_account_leaves_the_continuity_gate_with_gaps_visible(tmp_path: Path) -> None:
    from atlas_finance.paper_sessions import update_paper_sessions
    from atlas_finance.session_continuity import inspect_session_continuity

    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    update_paper_sessions(
        tmp_path, config_path=_write_paper_config(tmp_path / "paper.json"), now=NOW
    )
    later = datetime(2026, 1, 14, 22, tzinfo=UTC)
    arguments = {
        "config_path": Path("config/session_continuity.json"),
        "as_of": date(2026, 1, 14),
        "now": later,
    }
    blocked, _ = inspect_session_continuity(tmp_path, **arguments)
    _owner(tmp_path)
    _retire(tmp_path, _forecast_id(tmp_path), as_of=date(2026, 1, 14), now=later)

    summary, forecasts = inspect_session_continuity(tmp_path, **arguments)

    assert blocked["blocking_checks_passed"] is False and blocked["missing_sessions"] == 2
    assert summary["blocking_checks_passed"] is True
    assert summary["missing_sessions"] == 0
    assert summary["excluded_closed_forecasts"] == 1
    assert summary["excluded_missing_sessions"] == 2
    assert forecasts[0]["account_status"] == "closed"
    assert forecasts[0]["missing_dates"] == ["2026-01-13", "2026-01-14"]


def test_retired_forecast_never_counts_as_mature(tmp_path: Path) -> None:
    from atlas_finance.paper_sessions import update_paper_sessions

    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    config = _write_paper_config(tmp_path / "paper.json")
    before = update_paper_sessions(tmp_path, config_path=config, now=NOW)
    _owner(tmp_path)
    _retire(tmp_path, _forecast_id(tmp_path))

    after = update_paper_sessions(tmp_path, config_path=config, now=NOW + timedelta(minutes=1))

    assert before.summary["mature_forecasts"] == 1
    assert after.summary["mature_forecasts"] == 0
    assert after.summary["prospective_eligible_sessions"] == 1


def _days(start: date, count: int) -> list[date]:
    return [start + timedelta(days=index) for index in range(count)]


def test_planned_closure_requires_a_clean_run_to_mature() -> None:
    config = LifecycleConfig(1, "paper_account_lifecycle_v1", 3, 6)
    due = _days(date(2026, 3, 2), 5)

    assert planned_closure(eligible_dates=set(due[:2]), due_dates=due, config=config) is None
    clean = planned_closure(eligible_dates=set(due[:3]), due_dates=due, config=config)
    gapped = planned_closure(eligible_dates={due[0], due[2], due[3]}, due_dates=due, config=config)
    expired = planned_closure(
        eligible_dates={due[0], due[2], due[3]},
        due_dates=_days(date(2026, 3, 2), 6),
        config=config,
    )

    assert clean is not None and clean["reason"] == "matured"
    assert clean["close_date"] == due[2].isoformat()
    assert gapped is None
    assert expired is not None and expired["reason"] == "expired_incomplete"


def test_matured_account_closes_itself_and_keeps_counting(tmp_path: Path) -> None:
    from atlas_finance.paper_sessions import update_paper_sessions

    _seed_active_shadow(tmp_path, as_of=date(2026, 1, 12))
    paper_config = _write_paper_config(tmp_path / "paper.json")
    update_paper_sessions(tmp_path, config_path=paper_config, now=NOW)
    (tmp_path / "account_lifecycle.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "policy": "paper_account_lifecycle_v1",
                "close_after_eligible_sessions": 1,
                "close_after_elapsed_sessions": 5,
            }
        ),
        encoding="utf-8",
    )
    later = datetime(2026, 1, 13, 22, tzinfo=UTC)

    outcome = update_shadow_portfolios(
        tmp_path, as_of=date(2026, 1, 13), config_path=tmp_path / "shadow.json", now=later
    )
    replay = update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 13),
        config_path=tmp_path / "shadow.json",
        now=later + timedelta(minutes=1),
    )
    sessions = update_paper_sessions(tmp_path, config_path=paper_config, now=later)

    assert [event["event_type"] for event in outcome.events_appended] == ["account_closed"]
    assert outcome.events_appended[0]["payload"]["reason"] == "matured"
    assert outcome.payload["active_accounts"] == 0
    assert replay.events_appended == ()
    assert sessions.summary["mature_forecasts"] == 1


def test_repository_limits_are_coherent_and_contradictions_are_named(tmp_path: Path) -> None:
    from atlas_finance.limit_coherence import inspect_limit_coherence

    assert inspect_limit_coherence(Path("config"))["status"] == "coherent"
    copied = tmp_path / "config"
    shutil.copytree(Path("config"), copied)
    baseline = json.loads((copied / "quant_baseline.json").read_text("utf-8"))
    baseline["portfolio"]["max_weight"] = 0.45
    (copied / "quant_baseline.json").write_text(json.dumps(baseline), encoding="utf-8")

    result = inspect_limit_coherence(copied)

    assert result["status"] == "incoherent"
    assert "weight caps" in result["violations"][0]
    (copied / "account_lifecycle.json").unlink()
    assert inspect_limit_coherence(copied)["status"] == "unavailable"
