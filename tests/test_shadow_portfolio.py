from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest

from atlas_finance.quant.forward_validation import (
    ForwardValidationConfig,
    commit_forward_record,
    prepare_forward_validation,
)
from atlas_finance.shadow_portfolio import (
    SHADOW_POLICY,
    ShadowPortfolioError,
    load_shadow_portfolio_config,
    reconcile_shadow_events,
    update_shadow_portfolios,
)
from atlas_finance.storage import Warehouse

SYMBOLS = ("AAA", "BBB", "CCC")


def _write_config(path: Path, **overrides: object) -> Path:
    payload: dict[str, object] = {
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
    payload.update(overrides)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_forward_record(runtime_root: Path, issued_as_of: date = date(2026, 1, 10)) -> None:
    rows = [
        {"date": date(2026, 1, 9), "symbol": symbol, "asset_return": 0.01} for symbol in SYMBOLS
    ]
    result = prepare_forward_validation(
        runtime_root / "state" / "quant_forward_validation.jsonl",
        pl.DataFrame(rows),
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
        as_of=issued_as_of,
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


def _write_prices(
    runtime_root: Path,
    market_date: date,
    *,
    price: float,
    revision: int = 1,
) -> None:
    warehouse = Warehouse(runtime_root / "data" / "atlas.duckdb")
    warehouse.initialize()
    observed = datetime(
        market_date.year, market_date.month, market_date.day, 18 + revision, tzinfo=UTC
    ).replace(tzinfo=None)  # TIMESTAMP stores UTC without a timezone.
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
            f"{revision * 10 + index:064x}",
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


def _events(runtime_root: Path) -> list[dict[str, object]]:
    return [
        json.loads(line)
        for line in (runtime_root / "state" / "shadow_portfolio.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]


def test_prices_observed_after_now_cannot_create_a_fill(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    _write_prices(tmp_path, date(2026, 1, 11), price=100.0)
    config = _write_config(tmp_path / "shadow.json")
    before_observation = update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 11),
        config_path=config,
        now=datetime(2026, 1, 11, 18, tzinfo=UTC),
    )
    assert before_observation.payload["events_appended"] == 1
    assert [row["event_type"] for row in _events(tmp_path)] == ["account_opened"]


def test_shadow_account_waits_for_a_strictly_future_session(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    _write_prices(tmp_path, date(2026, 1, 10), price=100.0)
    config = _write_config(tmp_path / "shadow.json")

    outcome = update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 10),
        config_path=config,
        now=datetime(2026, 1, 10, 20, tzinfo=UTC),
    )

    assert outcome.payload["accounts"] == 1
    assert outcome.payload["active_accounts"] == 0
    assert outcome.payload["awaiting_entry_accounts"] == 1
    assert outcome.payload["events_appended"] == 1
    assert [event["event_type"] for event in _events(tmp_path)] == ["account_opened"]
    accounts = json.loads((outcome.artifact_dir / "accounts.json").read_text(encoding="utf-8"))
    assert accounts[0]["status"] == "awaiting_entry"
    assert accounts[0]["orders_sent"] == 0


def test_future_prices_create_reconciled_simulated_fill_and_mark(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    _write_prices(tmp_path, date(2026, 1, 10), price=1.0)
    _write_prices(tmp_path, date(2026, 1, 11), price=100.0)
    _write_prices(tmp_path, date(2026, 1, 12), price=110.0)
    config = _write_config(tmp_path / "shadow.json")

    outcome = update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 12),
        config_path=config,
        now=datetime(2026, 1, 12, 20, tzinfo=UTC),
    )

    assert outcome.payload["events_appended"] == 3
    events = _events(tmp_path)
    assert [event["event_type"] for event in events] == [
        "account_opened",
        "entry_simulated",
        "valuation",
    ]
    assert events[1]["occurred_as_of"] == "2026-01-11"
    assert events[2]["payload"]["valuation_date"] == "2026-01-12"
    assert events[2]["payload"]["total_return"] > 0.09
    accounts = json.loads((outcome.artifact_dir / "accounts.json").read_text(encoding="utf-8"))
    assert accounts[0]["status"] == "active"
    assert accounts[0]["reconciled"] is True
    assert accounts[0]["nav_usd"] > 109_000
    assert outcome.payload["broker_connected"] is False
    assert outcome.payload["orders_sent"] == 0


def test_same_cut_and_sources_are_event_idempotent(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    _write_prices(tmp_path, date(2026, 1, 11), price=100.0)
    config = _write_config(tmp_path / "shadow.json")
    first = update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 11),
        config_path=config,
        now=datetime(2026, 1, 11, 20, tzinfo=UTC),
    )
    second = update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 11),
        config_path=config,
        now=datetime(2026, 1, 11, 21, tzinfo=UTC),
    )

    assert first.payload["events_appended"] == 3
    assert second.payload["events_appended"] == 0
    assert len(_events(tmp_path)) == 3


def test_revised_same_cut_valuation_cannot_replace_recorded_paper_evidence(
    tmp_path: Path,
) -> None:
    _write_forward_record(tmp_path)
    _write_prices(tmp_path, date(2026, 1, 11), price=100.0)
    config = _write_config(tmp_path / "shadow.json")
    update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 11),
        config_path=config,
        now=datetime(2026, 1, 11, 20, tzinfo=UTC),
    )
    _write_prices(tmp_path, date(2026, 1, 11), price=105.0, revision=2)

    with pytest.raises(ShadowPortfolioError, match="different shadow valuation"):
        update_shadow_portfolios(
            tmp_path,
            as_of=date(2026, 1, 11),
            config_path=config,
            now=datetime(2026, 1, 11, 21, tzinfo=UTC),
        )


def test_tampered_shadow_ledger_fails_closed(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    _write_prices(tmp_path, date(2026, 1, 11), price=100.0)
    config = _write_config(tmp_path / "shadow.json")
    update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 11),
        config_path=config,
        now=datetime(2026, 1, 11, 20, tzinfo=UTC),
    )
    ledger = tmp_path / "state" / "shadow_portfolio.jsonl"
    ledger.write_text(
        ledger.read_text(encoding="utf-8").replace('"orders_sent": 0', '"orders_sent": 1', 1),
        encoding="utf-8",
    )

    with pytest.raises(ShadowPortfolioError, match="event hash|no-broker"):
        update_shadow_portfolios(
            tmp_path,
            as_of=date(2026, 1, 12),
            config_path=config,
            now=datetime(2026, 1, 12, 20, tzinfo=UTC),
        )


def test_reconciliation_detects_a_forged_nav_even_before_hashing(tmp_path: Path) -> None:
    _write_forward_record(tmp_path)
    _write_prices(tmp_path, date(2026, 1, 11), price=100.0)
    config_path = _write_config(tmp_path / "shadow.json")
    update_shadow_portfolios(
        tmp_path,
        as_of=date(2026, 1, 11),
        config_path=config_path,
        now=datetime(2026, 1, 11, 20, tzinfo=UTC),
    )
    events = _events(tmp_path)
    events[-1]["payload"]["nav_usd"] = 999_999.0

    with pytest.raises(ShadowPortfolioError, match="NAV does not reconcile"):
        reconcile_shadow_events(events, config=load_shadow_portfolio_config(config_path))


def test_shadow_config_rejects_broker_like_risk_expansion(tmp_path: Path) -> None:
    leveraged = _write_config(tmp_path / "leveraged.json", allow_leverage=True)
    unknown = _write_config(tmp_path / "unknown.json", broker_endpoint="localhost")

    with pytest.raises(ShadowPortfolioError, match="leverage are forbidden"):
        load_shadow_portfolio_config(leveraged)
    with pytest.raises(ShadowPortfolioError, match="unknown fields"):
        load_shadow_portfolio_config(unknown)
