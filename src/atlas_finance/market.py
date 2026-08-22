from __future__ import annotations

import json
import math
import statistics
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from atlas_finance import __version__
from atlas_finance.connectors.market_data import MarketDataClient, MarketDataResponseError
from atlas_finance.market_quality import validate_market_price_bundle
from atlas_finance.storage import Warehouse


@dataclass(frozen=True)
class MarketHistoryOutcome:
    run_id: str
    symbol: str
    artifact_dir: Path
    warehouse_path: Path
    summary: dict[str, object]


def build_market_history(
    runtime_root: Path,
    *,
    symbol: str,
    client: MarketDataClient,
    refresh: bool = False,
    offline: bool = False,
) -> MarketHistoryOutcome:
    runtime_root = runtime_root.resolve()
    started = datetime.now(UTC)
    bundle = client.fetch_daily(symbol, refresh=refresh, offline=offline)
    quality = validate_market_price_bundle(bundle)
    if not quality.is_valid:
        raise MarketDataResponseError(
            "market data quality gate failed: " + "; ".join(quality.errors)
        )

    run_id = f"market-{bundle.symbol}-{started.strftime('%Y%m%dT%H%M%S%fZ')}"
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    warehouse.write_market_prices_eod(bundle.prices)

    summary = _summarize_prices(bundle.prices) | {
        "run_id": run_id,
        "symbol": bundle.symbol,
        "provider": bundle.provider,
        "price_basis": bundle.price_basis,
        "currency": bundle.currency,
        "availability_policy": bundle.availability_policy,
        "observed_at": bundle.snapshot.observed_at,
        "quality": quality.to_dict(),
    }
    output_dir = runtime_root / "artifacts" / "market" / bundle.symbol / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    bundle.prices.write_csv(output_dir / "prices.csv")
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )
    manifest = {
        "atlas_version": __version__,
        "run_id": run_id,
        "generated_at": started.isoformat(),
        "symbol": bundle.symbol,
        "source": {
            "url": bundle.snapshot.url,
            "observed_at": bundle.snapshot.observed_at,
            "sha256": bundle.snapshot.sha256,
            "cache_hit": bundle.snapshot.cache_hit,
            "local_snapshot": str(bundle.snapshot.path.relative_to(runtime_root)),
        },
        "quality": quality.to_dict(),
        "artifacts": ["prices.csv", "summary.json"],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    warehouse.record_market_update(
        run_id=run_id,
        symbol=bundle.symbol,
        generated_at=started.isoformat(),
        summary=summary,
        artifact_dir=str(output_dir.relative_to(runtime_root)),
        source_hash=bundle.snapshot.sha256,
    )
    return MarketHistoryOutcome(run_id, bundle.symbol, output_dir, warehouse_path, summary)


def _summarize_prices(prices: pl.DataFrame) -> dict[str, object]:
    ordered = prices.sort("date")
    closes = [float(value) for value in ordered.get_column("close").to_list()]
    returns = [closes[index] / closes[index - 1] - 1.0 for index in range(1, len(closes))]
    recent_returns = returns[-252:]
    volatility = (
        statistics.stdev(recent_returns) * math.sqrt(252.0) if len(recent_returns) > 1 else 0.0
    )
    peak = closes[0]
    max_drawdown = 0.0
    for value in closes:
        peak = max(peak, value)
        max_drawdown = min(max_drawdown, value / peak - 1.0)
    adjusted_available = bool(
        "adjusted_close" in ordered.columns
        and ordered.get_column("adjusted_close").null_count() == 0
    )
    actions_available = bool(
        adjusted_available
        and "dividend_amount" in ordered.columns
        and "split_coefficient" in ordered.columns
        and ordered.get_column("dividend_amount").null_count() == 0
        and ordered.get_column("split_coefficient").null_count() == 0
    )
    return {
        "rows": ordered.height,
        "start_date": str(ordered.get_column("date").min()),
        "end_date": str(ordered.get_column("date").max()),
        "latest_close": closes[-1],
        "raw_price_return_21d": _period_return(closes, 21),
        "raw_price_return_63d": _period_return(closes, 63),
        "raw_price_return_252d": _period_return(closes, 252),
        "raw_price_annualized_volatility_252d": volatility,
        "raw_price_max_drawdown_full_history": max_drawdown,
        "adjusted_close_available": adjusted_available,
        "corporate_actions_identified": actions_available,
        "dividend_events": (
            int((ordered.get_column("dividend_amount") > 0).sum()) if actions_available else 0
        ),
        "split_events": (
            int((ordered.get_column("split_coefficient") != 1.0).sum())
            if actions_available
            else 0
        ),
    }


def _period_return(closes: list[float], observations: int) -> float | None:
    if len(closes) <= observations:
        return None
    return closes[-1] / closes[-1 - observations] - 1.0
