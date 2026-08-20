from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import duckdb
import polars as pl

from atlas_finance import __version__
from atlas_finance.pipeline import run_demo
from atlas_finance.runtime import resolve_runtime_root
from atlas_finance.storage import Warehouse


def _doctor(runtime_root: Path) -> int:
    runtime_root.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(runtime_root)
    result = {
        "status": "ready",
        "atlas_version": __version__,
        "python": sys.version.split()[0],
        "duckdb": duckdb.__version__,
        "polars": pl.__version__,
        "runtime_root": str(runtime_root),
        "free_disk_gb": round(usage.free / 1024**3, 2),
        "live_trading": False,
    }
    print(json.dumps(result, indent=2))
    return 0


def _demo(runtime_root: Path) -> int:
    outcome = run_demo(runtime_root)
    print(
        json.dumps(
            {
                "status": "success",
                "run_id": outcome.run_id,
                "report": str(outcome.report_path),
                "warehouse": str(outcome.warehouse_path),
                "summary": outcome.summary,
            },
            indent=2,
        )
    )
    return 0


def _status(runtime_root: Path) -> int:
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    if not warehouse_path.exists():
        print(json.dumps({"status": "empty", "message": "run atlas demo first"}, indent=2))
        return 0
    print(json.dumps(Warehouse(warehouse_path).latest_runs(), indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="atlas", description="Atlas local research core")
    parser.add_argument(
        "--runtime",
        default=None,
        help="runtime data directory; defaults to ATLAS_HOME or the local application-data folder",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("doctor", help="check the local runtime")
    subparsers.add_parser("demo", help="run the audited offline demonstration")
    subparsers.add_parser("status", help="show the latest research runs")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    runtime_root = resolve_runtime_root(args.runtime)
    actions = {"doctor": _doctor, "demo": _demo, "status": _status}
    raise SystemExit(actions[args.command](runtime_root))
