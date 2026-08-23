from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import polars as pl
import pytest

from atlas_finance.quant.pipeline import QuantRunError, _load_exit_events, run_quant_baseline
from atlas_finance.storage import Warehouse

PROJECT_ROOT = Path(__file__).parents[1]


def _write_market_fixture(runtime_root: Path, periods: int = 1250) -> tuple[list[str], date]:
    symbols = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    rows: list[dict[str, object]] = []
    start = date(2018, 1, 1)
    observed = datetime(2026, 1, 1, tzinfo=UTC)
    for symbol_index, symbol in enumerate(symbols):
        for index in range(periods):
            value = 50.0 * (1.0 + 0.00015 * (symbol_index + 1)) ** index
            value *= 1.0 + 0.01 * math.sin((index + symbol_index * 4) / 11.0)
            rows.append(
                {
                    "symbol": symbol,
                    "date": start + timedelta(days=index),
                    "open": value * 0.999,
                    "high": value * 1.002,
                    "low": value * 0.998,
                    "close": value,
                    "adjusted_close": value,
                    "volume": 1_000_000 + symbol_index * 100_000,
                    "dividend_amount": 0.0,
                    "split_coefficient": 1.0,
                    "currency": "USD",
                    "price_basis": "adjusted_and_raw",
                    "provider": "fixture",
                    "source": "offline_test",
                    "source_url": f"https://example.invalid/{symbol}",
                    "source_hash": f"{symbol_index + 1:064x}",
                    "observed_at": observed,
                    "availability_policy": "next_bar",
                }
            )
    warehouse = Warehouse(runtime_root / "data" / "atlas.duckdb")
    warehouse.initialize()
    warehouse.write_market_prices_eod(pl.DataFrame(rows))
    return symbols, start + timedelta(days=periods - 1)


def test_quant_pipeline_writes_audited_frontend_contract(tmp_path: Path) -> None:
    symbols, as_of = _write_market_fixture(tmp_path)
    watchlist = tmp_path / "watchlist.json"
    watchlist.write_text(json.dumps({"tickers": symbols}), encoding="utf-8")
    universe = tmp_path / "quant_universe.json"
    universe.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "universe_id": "offline_fixture_universe",
                "label": "Offline fixture universe",
                "membership_mode": "current_snapshot_backfill",
                "survivorship_controlled": False,
                "delistings_included": False,
                "research_policy": "diagnostic_only_no_investment_claim",
                "memberships": [
                    {
                        "symbol": symbol,
                        "valid_from": None,
                        "valid_to": None,
                        "observed_at": "2026-01-01",
                        "source_reference": "tests/offline-watchlist",
                    }
                    for symbol in symbols
                ],
            }
        ),
        encoding="utf-8",
    )
    optimization = tmp_path / "quant_optimization.json"
    optimization_payload = json.loads(
        (PROJECT_ROOT / "config" / "quant_optimization.json").read_text(encoding="utf-8")
    )
    optimization_payload["sectors"] = {
        "AAA": "Technology",
        "BBB": "Technology",
        "CCC": "Health Care",
        "DDD": "Industrials",
        "EEE": "Consumer Staples",
    }
    optimization_payload["max_volatility_ratio_vs_equal_weight"] = 1.0
    optimization.write_text(json.dumps(optimization_payload), encoding="utf-8")

    outcome = run_quant_baseline(
        tmp_path,
        watchlist_path=watchlist,
        config_path=PROJECT_ROOT / "config" / "quant_baseline.json",
        as_of=as_of,
        universe_path=universe,
        capacity_path=PROJECT_ROOT / "config" / "quant_capacity.json",
        optimization_path=optimization,
    )

    summary = json.loads((outcome.artifact_dir / "summary.json").read_text(encoding="utf-8"))
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    manifest = json.loads((outcome.artifact_dir / "manifest.json").read_text(encoding="utf-8"))
    assert outcome.report_path.exists()
    assert (outcome.artifact_dir / "features.parquet").exists()
    assert (outcome.artifact_dir / "latest_portfolio.json").exists()
    assert (outcome.artifact_dir / "strategy_comparison.csv").exists()
    assert (outcome.artifact_dir / "strategy_fold_metrics.csv").exists()
    assert (outcome.artifact_dir / "fundamentals_pit.csv").exists()
    assert (outcome.artifact_dir / "tournament.json").exists()
    assert (outcome.artifact_dir / "monitoring.json").exists()
    assert (outcome.artifact_dir / "universe_contract.json").exists()
    assert (outcome.artifact_dir / "capacity.json").exists()
    assert (outcome.artifact_dir / "capacity_summary.csv").exists()
    assert (outcome.artifact_dir / "capacity_trades.csv").exists()
    assert (outcome.artifact_dir / "robustness_cost_scenarios.csv").exists()
    assert (outcome.artifact_dir / "optimization.json").exists()
    assert (outcome.artifact_dir / "optimization_diagnostics.csv").exists()
    assert (outcome.artifact_dir / "optimized_equity.csv").exists()
    assert (outcome.artifact_dir / "execution_impact.json").exists()
    assert (outcome.artifact_dir / "execution_impact_summary.csv").exists()
    assert (outcome.artifact_dir / "execution_intraday_schedule.csv").exists()
    assert (outcome.artifact_dir / "evidence_contract.json").exists()
    assert (outcome.artifact_dir / "statistical_evidence.json").exists()
    assert (outcome.artifact_dir / "statistical_evidence_summary.csv").exists()
    assert (outcome.artifact_dir / "oos_returns.csv").exists()
    assert (outcome.artifact_dir / "forward_validation.json").exists()
    assert (outcome.artifact_dir / "forward_record.json").exists()
    assert (outcome.artifact_dir / "forward_evaluations.csv").exists()
    assert summary["status"] == "complete"
    assert summary["research_ready"] is True
    assert summary["investment_ready"] is False
    assert summary["live_trading"] is False
    assert summary["folds"] > 0
    assert summary["tournament"]["strategy_count"] == 4
    assert summary["tournament"]["complete_strategies"] == 3
    assert summary["tournament"]["automatic_winner"] is None
    assert summary["tournament"]["common_evaluation_window"]["same_observation_count"] is True
    assert summary["universe_contract"]["backfilled_current_snapshot"] is True
    assert summary["capacity"]["automatic_aum"] is None
    assert summary["robustness"]["automatic_selection"] is None
    assert summary["optimization"]["status"] == "complete"
    assert summary["optimization"]["automatic_selection"] is None
    assert summary["execution_impact"]["status"] == "complete"
    assert summary["execution_impact"]["orders_created"] == 0
    assert summary["evidence"]["registration_status"] == "retrospective_not_preregistered"
    assert summary["evidence"]["statistical_significance_claim"] is None
    assert summary["evidence"]["automatic_selection"] is None
    assert summary["forward_validation"]["status"] == "historical_replay_not_registered"
    assert summary["forward_validation"]["ledger_records"] == 0
    assert summary["forward_validation"]["automatic_promotion"] is None
    assert not (tmp_path / "state" / "quant_forward_validation.jsonl").exists()
    assert audit["blocking_checks_passed"] is True
    assert manifest["live_trading"] is False
    assert "features.parquet" in manifest["artifact_sha256"]
    assert "strategies/factor_momentum/equity.csv" in manifest["artifact_sha256"]
    assert "statistical_evidence.json" in manifest["artifact_sha256"]
    assert "optimization.json" in manifest["artifact_sha256"]
    assert "execution_impact.json" in manifest["artifact_sha256"]
    assert "forward_validation.json" in manifest["artifact_sha256"]
    with duckdb.connect(str(outcome.warehouse_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM quant_runs").fetchone()[0] == 1
        assert connection.execute(
            "SELECT investment_ready, live_trading FROM quant_runs"
        ).fetchone() == (False, False)


def test_exit_return_loader_requires_price_identity_and_immutable_hash(tmp_path: Path) -> None:
    path = tmp_path / "quant_exit_returns.csv"
    pl.DataFrame(
        {
            "symbol": ["OLD"],
            "delisting_date": [date(2020, 1, 4)],
            "last_trade_date": [date(2020, 1, 3)],
            "previous_trade_date": [date(2020, 1, 2)],
            "exit_adjusted_close": [8.0],
            "previous_adjusted_close": [10.0],
            "exit_return": [-0.2],
            "price_source_hash": ["a" * 64],
            "status": ["complete"],
            "liquidation_policy": ["last_verified_close_on_or_before_delisting"],
        }
    ).write_csv(path)

    loaded = _load_exit_events(path)

    assert loaded is not None
    assert loaded.row(0, named=True)["exit_return"] == pytest.approx(-0.2)
    assert loaded.schema["last_trade_date"] == pl.Date


def test_exit_return_loader_rejects_inconsistent_terminal_return(tmp_path: Path) -> None:
    path = tmp_path / "quant_exit_returns.csv"
    pl.DataFrame(
        {
            "symbol": ["OLD"],
            "delisting_date": [date(2020, 1, 4)],
            "last_trade_date": [date(2020, 1, 3)],
            "previous_trade_date": [date(2020, 1, 2)],
            "exit_adjusted_close": [8.0],
            "previous_adjusted_close": [10.0],
            "exit_return": [-0.1],
            "price_source_hash": ["a" * 64],
            "status": ["complete"],
            "liquidation_policy": ["last_verified_close_on_or_before_delisting"],
        }
    ).write_csv(path)

    with pytest.raises(QuantRunError, match="invalid or inconsistent"):
        _load_exit_events(path)
