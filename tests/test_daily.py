from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from atlas_finance.connectors.sec import SecClient
from atlas_finance.daily import DailyRunError, load_watchlist, run_daily
from atlas_finance.storage import Warehouse


def _write_watchlist(path: Path, tickers: list[object]) -> Path:
    path.write_text(json.dumps({"name": "test", "tickers": tickers}), encoding="utf-8")
    return path


def test_daily_offline_proposes_work_for_missing_dossiers_without_network(
    tmp_path: Path,
) -> None:
    watchlist = _write_watchlist(tmp_path / "watchlist.json", ["aapl", "MSFT"])
    sec_client = SecClient(
        tmp_path,
        user_agent=None,
        transport=lambda *_: (_ for _ in ()).throw(AssertionError("network used")),
        minimum_interval_seconds=0,
    )

    outcome = run_daily(
        tmp_path,
        watchlist_path=watchlist,
        as_of=date(2025, 12, 31),
        sec_client=sec_client,
        market_client=None,
        offline=True,
    )

    assert outcome.summary["mode"] == "offline"
    assert outcome.summary["watchlist"] == ["AAPL", "MSFT"]
    assert outcome.summary["research_completed"] == 0
    assert outcome.summary["alerts_created"] == 0
    assert outcome.summary["tasks_proposed"] == 2
    tasks = json.loads((outcome.artifact_dir / "tasks.json").read_text("utf-8"))
    assert all("atlas company" in task["task"] for task in tasks)
    with duckdb.connect(str(outcome.warehouse_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM daily_runs").fetchone()[0] == 1


def test_watchlist_normalizes_duplicates_and_rejects_invalid_ticker(tmp_path: Path) -> None:
    valid = _write_watchlist(tmp_path / "valid.json", ["aapl", "AAPL", "BRK.B"])
    invalid = _write_watchlist(tmp_path / "invalid.json", ["AAPL", "BAD TICKER"])

    assert load_watchlist(valid) == ["AAPL", "BRK.B"]
    with pytest.raises(DailyRunError, match="Invalid watchlist ticker"):
        load_watchlist(invalid)


def test_daily_ollama_changes_policy_skips_unchanged_ticker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    watchlist = _write_watchlist(tmp_path / "watchlist.json", ["ATLS"])
    monkeypatch.setattr(Warehouse, "load_company", lambda *_: object())
    monkeypatch.setattr(
        "atlas_finance.daily.build_research",
        lambda *_args, **_kwargs: SimpleNamespace(
            run_id="research-1",
            report_path=tmp_path / "report.html",
            summary={
                "readiness": "partial",
                "alerts": 0,
                "alert_severity": {"high": 0, "medium": 0},
            },
        ),
    )
    sec_client = SecClient(tmp_path, user_agent=None, minimum_interval_seconds=0)

    outcome = run_daily(
        tmp_path,
        watchlist_path=watchlist,
        as_of=date(2026, 8, 21),
        sec_client=sec_client,
        market_client=None,
        offline=True,
        ollama_model="qwen3:4b",
        ollama_transport=lambda *_: (_ for _ in ()).throw(AssertionError("Ollama called")),
    )

    payload = json.loads((outcome.artifact_dir / "daily.json").read_text("utf-8"))
    assert outcome.summary["ollama_policy"] == "changes"
    assert outcome.summary["drafts_created"] == 0
    assert payload["results"][0]["ollama"] == "skipped_no_material_changes"


def test_daily_rejects_unknown_ollama_policy(tmp_path: Path) -> None:
    with pytest.raises(DailyRunError, match="ollama_policy"):
        run_daily(
            tmp_path,
            watchlist_path=tmp_path / "missing.json",
            as_of=date(2026, 8, 21),
            sec_client=SecClient(tmp_path, user_agent=None),
            market_client=None,
            ollama_policy="sometimes",
        )
