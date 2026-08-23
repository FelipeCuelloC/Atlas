from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl

from atlas_finance.connectors.market_data import MarketPriceBundle, MarketSnapshot
from atlas_finance.connectors.tiingo import TiingoClient
from atlas_finance.connectors.tiingo_directory import (
    DirectoryBundle,
    DirectorySnapshot,
    MetadataSnapshot,
    TiingoDirectoryClient,
    TiingoMetadataClient,
    build_historical_cohort,
)
from atlas_finance.quant.lifecycle_pipeline import run_lifecycle_ingestion

PROJECT_ROOT = Path(__file__).parents[1]


def _directory(tmp_path: Path) -> DirectoryBundle:
    observed = datetime(2026, 1, 1)
    directory_hash = "d" * 64
    listings = pl.DataFrame(
        {
            "symbol": ["AAA", "BBB", "OLD"],
            "exchange": ["NYSE", "NASDAQ", "NYSE"],
            "asset_type": ["Stock", "Stock", "Stock"],
            "currency": ["USD", "USD", "USD"],
            "start_date": [date(2010, 1, 1)] * 3,
            "end_date": [date(2020, 1, 10), date(2020, 1, 10), date(2020, 1, 5)],
            "observed_at": [observed] * 3,
            "source_hash": [directory_hash] * 3,
            "source_url": ["https://example.invalid/directory"] * 3,
            "source_reference": [f"fixture#{index}" for index in range(3)],
        }
    )
    snapshot = DirectorySnapshot(
        b"fixture",
        "2026-01-01T00:00:00+00:00",
        directory_hash,
        tmp_path / "directory.zip",
        "https://example.invalid/directory",
        True,
    )
    return DirectoryBundle(listings, snapshot)


def _price_bundle(tmp_path: Path, symbol: str) -> MarketPriceBundle:
    final_index = 4 if symbol == "OLD" else 9
    price_hash = {"AAA": "1", "BBB": "2", "OLD": "3"}[symbol] * 64
    rows: list[dict[str, object]] = []
    for index in range(final_index + 1):
        current = date(2020, 1, 1) + timedelta(days=index)
        price = (10.0 - 0.5 * index) if symbol == "OLD" else 10.0 + index
        rows.append(
            {
                "symbol": symbol,
                "date": current,
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "adjusted_close": price,
                "volume": 1_000_000,
                "dividend_amount": 0.0,
                "split_coefficient": 1.0,
                "currency": "USD",
                "price_basis": "raw_ohlcv_with_adjusted_close_and_actions",
                "provider": "tiingo",
                "source": "tiingo:EOD",
                "source_url": f"https://example.invalid/{symbol}",
                "source_hash": price_hash,
                "observed_at": datetime(2026, 1, 1, tzinfo=UTC),
                "availability_policy": "next_bar",
            }
        )
    snapshot = MarketSnapshot(
        b"fixture",
        f"https://example.invalid/{symbol}",
        "2026-01-01T00:00:00+00:00",
        price_hash,
        tmp_path / f"{symbol}.json",
        True,
    )
    return MarketPriceBundle(
        symbol,
        "tiingo",
        "raw_ohlcv_with_adjusted_close_and_actions",
        "USD",
        "next_bar",
        pl.DataFrame(rows),
        snapshot,
    )


def test_lifecycle_ingestion_materializes_verified_historical_contract(
    tmp_path: Path, monkeypatch
) -> None:
    directory = _directory(tmp_path)
    cohort = build_historical_cohort(
        directory,
        formation_date=date(2020, 1, 1),
        sample_size=3,
        seed="offline-lifecycle-test",
        exchanges={"NYSE", "NASDAQ"},
    )
    expected_symbols = cohort["symbol"].to_list()
    config = tmp_path / "historical_universe.json"
    config.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "universe_id": "offline_lifecycle_cohort",
                "label": "Offline lifecycle cohort",
                "formation_date": "2020-01-01",
                "sample_size": 3,
                "sample_seed": "offline-lifecycle-test",
                "exchanges": ["NYSE", "NASDAQ"],
                "expected_directory_sha256": "d" * 64,
                "expected_symbols": expected_symbols,
                "maximum_exit_gap_days": 2,
                "sectors": {
                    symbol: f"Sector {index}"
                    for index, symbol in enumerate(expected_symbols)
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        TiingoDirectoryClient,
        "fetch",
        lambda self, **_kwargs: directory,
    )

    def fake_search(self, ticker: str, **_kwargs):
        active = ticker != "OLD"
        digest = ({"AAA": "a", "BBB": "b", "OLD": "c"}[ticker]) * 64
        snapshot = MetadataSnapshot(
            b"fixture",
            ticker,
            "2026-01-01T00:00:00+00:00",
            digest,
            tmp_path / f"search-{ticker}.json",
            f"https://example.invalid/search/{ticker}",
            True,
        )
        return (
            {
                "symbol": ticker,
                "name": f"{ticker} Corp",
                "asset_type": "Stock",
                "is_active": active,
                "metadata_start_date": date(2010, 1, 1),
                "metadata_end_date": (
                    date(2020, 1, 10) if active else date(2020, 1, 5)
                ),
                "exchange_code": "NASDAQ" if ticker == "BBB" else "NYSE",
                "delisted_marker": not active,
                "observed_at": datetime(2026, 1, 1),
                "source_hash": digest,
                "source_url": snapshot.url,
                "source_reference": snapshot.path.as_posix(),
            },
            snapshot,
        )

    monkeypatch.setattr(TiingoMetadataClient, "fetch_exact", fake_search)
    monkeypatch.setattr(
        TiingoClient,
        "fetch_daily",
        lambda self, symbol, **_kwargs: _price_bundle(tmp_path, symbol),
    )

    outcome = run_lifecycle_ingestion(
        tmp_path,
        config_path=config,
        tiingo_api_key="not-persisted-fixture-token",
        optimization_template_path=PROJECT_ROOT / "config" / "quant_optimization.json",
        offline=True,
    )

    summary = json.loads((outcome.artifact_dir / "summary.json").read_text("utf-8"))
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text("utf-8"))
    universe = json.loads(outcome.universe_path.read_text("utf-8"))
    manifest = json.loads((outcome.artifact_dir / "manifest.json").read_text("utf-8"))
    exits = pl.read_csv(
        outcome.exit_returns_path,
        try_parse_dates=True,
        schema_overrides={"price_source_hash": pl.String},
    )

    assert summary["status"] == "complete"
    assert summary["active_symbols"] == 2
    assert summary["delisted_symbols"] == 1
    assert summary["verified_exit_returns"] == 1
    assert summary["historical_index_membership_claim"] is None
    assert audit["survivorship_controlled"] is True
    assert universe["survivorship_controlled"] is True
    assert universe["delistings_included"] is True
    assert exits.row(0, named=True)["symbol"] == "OLD"
    assert exits.row(0, named=True)["last_trade_date"] == date(2020, 1, 5)
    assert manifest["api_tokens_persisted"] is False
    assert manifest["orders_created"] == 0
    assert "quant_exit_returns.csv" in manifest["artifact_sha256"]
    assert "not-persisted-fixture-token" not in (outcome.artifact_dir / "manifest.json").read_text(
        "utf-8"
    )
