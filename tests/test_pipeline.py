from __future__ import annotations

import json
from pathlib import Path

import duckdb

from atlas_finance.pipeline import run_demo


def test_demo_pipeline_creates_auditable_run(tmp_path: Path) -> None:
    outcome = run_demo(tmp_path)

    assert outcome.report_path.exists()
    assert (outcome.report_path.parent / "manifest.json").exists()
    manifest = json.loads((outcome.report_path.parent / "manifest.json").read_text("utf-8"))
    assert manifest["quality"]["is_valid"] is True
    assert manifest["parameters"]["transaction_cost_bps"] == 5.0

    with duckdb.connect(str(outcome.warehouse_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM market_prices").fetchone()[0] == 1280
        assert connection.execute("SELECT count(*) FROM research_runs").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM equity_curve").fetchone()[0] == 320
