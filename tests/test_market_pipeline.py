from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from atlas_finance.connectors.alpha_vantage import ADJUSTED_PRICE_BASIS, AlphaVantageClient
from atlas_finance.market import build_market_history
from atlas_finance.storage import Warehouse

FIXTURE = Path(__file__).parent / "fixtures" / "market" / "alpha_vantage_daily.csv"
ADJUSTED_FIXTURE = (
    Path(__file__).parent / "fixtures" / "market" / "alpha_vantage_daily_adjusted.csv"
)


def test_market_history_persists_prices_and_artifacts(tmp_path: Path) -> None:
    client = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        transport=lambda *_: FIXTURE.read_bytes(),
    )

    outcome = build_market_history(tmp_path, symbol="AAPL", client=client)

    assert (outcome.artifact_dir / "prices.csv").exists()
    manifest = json.loads((outcome.artifact_dir / "manifest.json").read_text("utf-8"))
    assert manifest["quality"]["is_valid"] is True
    assert manifest["source"]["sha256"]
    assert "apikey" not in manifest["source"]["url"]
    assert outcome.summary["latest_close"] == 107.0
    with duckdb.connect(str(outcome.warehouse_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM market_prices_eod").fetchone()[0] == 5
        assert connection.execute("SELECT count(*) FROM market_data_updates").fetchone()[0] == 1
        assert (
            connection.execute(
                "SELECT count(DISTINCT source_hash) FROM market_prices_eod"
            ).fetchone()[0]
            == 1
        )


def test_market_storage_preserves_revisions_and_exposes_latest_view(tmp_path: Path) -> None:
    original = FIXTURE.read_bytes()
    revised = original.replace(
        b"2025-01-08,105.00,108.00,104.00,107.00",
        b"2025-01-08,105.00,109.00,104.00,108.00",
    )
    first = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        transport=lambda *_: original,
    )
    build_market_history(tmp_path, symbol="AAPL", client=first)
    build_market_history(tmp_path, symbol="AAPL", client=first, offline=True)
    revised_client = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        transport=lambda *_: revised,
    )
    outcome = build_market_history(
        tmp_path,
        symbol="AAPL",
        client=revised_client,
        refresh=True,
    )

    with duckdb.connect(str(outcome.warehouse_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM market_prices_eod").fetchone()[0] == 10
        assert (
            connection.execute("SELECT count(*) FROM market_prices_eod_latest").fetchone()[0] == 5
        )
        latest_close = connection.execute(
            "SELECT close FROM market_prices_eod_latest ORDER BY date DESC LIMIT 1"
        ).fetchone()[0]
        assert latest_close == 108.0
        assert connection.execute("SELECT count(*) FROM market_data_updates").fetchone()[0] == 3


def test_market_history_accepts_relative_runtime_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_root = Path("runtime")
    client = AlphaVantageClient(
        runtime_root,
        api_key="test-key",
        transport=lambda *_: FIXTURE.read_bytes(),
    )

    outcome = build_market_history(runtime_root, symbol="AAPL", client=client)

    assert outcome.artifact_dir.is_absolute()
    assert (outcome.artifact_dir / "manifest.json").exists()


def test_adjusted_history_is_preferred_over_raw_without_duplicate_dates(tmp_path: Path) -> None:
    build_market_history(
        tmp_path,
        symbol="AAPL",
        client=AlphaVantageClient(
            tmp_path,
            api_key="test-key",
            transport=lambda *_: FIXTURE.read_bytes(),
        ),
    )
    build_market_history(
        tmp_path,
        symbol="AAPL",
        client=AlphaVantageClient(
            tmp_path,
            api_key="test-key",
            adjusted=True,
            transport=lambda *_: ADJUSTED_FIXTURE.read_bytes(),
        ),
    )

    prices = Warehouse(tmp_path / "data" / "atlas.duckdb").load_market_prices(
        "AAPL", as_of="2025-12-31"
    )

    assert prices.height == 5
    assert set(prices.get_column("price_basis")) == {ADJUSTED_PRICE_BASIS}
    assert prices.get_column("split_coefficient").null_count() == 0
