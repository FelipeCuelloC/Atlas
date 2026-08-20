from __future__ import annotations

import hashlib
import json
import math
import statistics
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import polars as pl

from atlas_finance import __version__
from atlas_finance.demo_data import generate_demo_prices
from atlas_finance.quality import validate_prices
from atlas_finance.report import write_report
from atlas_finance.research import run_momentum_backtest
from atlas_finance.storage import Warehouse


@dataclass(frozen=True)
class RunOutcome:
    run_id: str
    report_path: Path
    warehouse_path: Path
    summary: dict[str, object]


def _summarize(equity: pl.DataFrame) -> dict[str, object]:
    returns = [float(value) for value in equity.get_column("net_return").to_list()]
    equity_values = [float(value) for value in equity.get_column("equity").to_list()]
    final_equity = equity_values[-1]
    mean_return = statistics.fmean(returns)
    daily_volatility = statistics.stdev(returns) if len(returns) > 1 else 0.0
    sharpe = mean_return / daily_volatility * math.sqrt(252.0) if daily_volatility else 0.0

    peak = equity_values[0]
    max_drawdown = 0.0
    for value in equity_values:
        peak = max(peak, value)
        max_drawdown = min(max_drawdown, value / peak - 1.0)

    return {
        "total_return": final_equity - 1.0,
        "annualized_volatility": daily_volatility * math.sqrt(252.0),
        "sharpe": sharpe,
        "max_drawdown": max_drawdown,
        "total_cost": float(equity.get_column("cost").sum()),
        "observations": equity.height,
        "start_date": str(equity.get_column("date").min()),
        "end_date": str(equity.get_column("date").max()),
    }


def run_demo(runtime_root: Path) -> RunOutcome:
    runtime_root = runtime_root.resolve()
    started = datetime.now(UTC)
    parameters: dict[str, object] = {
        "dataset": "synthetic_demo",
        "periods": 320,
        "lookback": 20,
        "top_n": 2,
        "transaction_cost_bps": 5.0,
        "seed": 20260819,
    }
    prices = generate_demo_prices(periods=int(parameters["periods"]), seed=int(parameters["seed"]))
    quality = validate_prices(prices)
    if not quality.is_valid:
        raise ValueError("price quality gate failed: " + "; ".join(quality.errors))

    source_bytes = prices.write_csv().encode("utf-8")
    data_hash = hashlib.sha256(source_bytes).hexdigest()
    run_id = f"{started.strftime('%Y%m%dT%H%M%S%fZ')}-{data_hash[:8]}"

    result = run_momentum_backtest(
        prices,
        lookback=int(parameters["lookback"]),
        top_n=int(parameters["top_n"]),
        transaction_cost_bps=float(parameters["transaction_cost_bps"]),
    )
    summary = _summarize(result.equity) | {
        "run_id": run_id,
        "data_sha256": data_hash,
        "strategy": "cross_sectional_momentum_demo",
    }

    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    warehouse.write_prices(prices)

    output_dir = runtime_root / "artifacts" / "runs" / run_id
    report_path = write_report(
        output_dir,
        run_id=run_id,
        summary=summary,
        quality=quality.to_dict(),
        equity=result.equity,
        signals=result.signals,
    )
    manifest = {
        "atlas_version": __version__,
        "duckdb_version": duckdb.__version__,
        "polars_version": pl.__version__,
        "run_id": run_id,
        "started_at": started.isoformat(),
        "runtime_root": str(runtime_root),
        "data_sha256": data_hash,
        "parameters": parameters,
        "quality": quality.to_dict(),
        "artifacts": ["equity.csv", "signals.csv", "summary.json", "report.html"],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    warehouse.record_run(
        run_id=run_id,
        started_at=started.isoformat(),
        data_hash=data_hash,
        parameters=parameters,
        quality=quality.to_dict(),
        summary=summary,
        artifact_dir=str(output_dir.relative_to(runtime_root)),
        signals=result.signals,
        equity=result.equity,
    )
    return RunOutcome(
        run_id=run_id,
        report_path=report_path,
        warehouse_path=warehouse_path,
        summary=summary,
    )
