from __future__ import annotations

import json
from pathlib import Path

from atlas_finance.audit import run_stage2_audit
from atlas_finance.terminal import build_terminal


def _watchlist(tmp_path: Path) -> Path:
    path = tmp_path / "watchlist.json"
    path.write_text(json.dumps({"tickers": ["AAPL", "MSFT"]}), encoding="utf-8")
    return path


def test_terminal_renders_pending_watchlist_without_data(tmp_path: Path) -> None:
    outcome = build_terminal(tmp_path, watchlist_path=_watchlist(tmp_path))

    assert outcome.path.exists()
    assert outcome.summary_path.exists()
    assert outcome.summary["dossiers_ready"] == 0
    assert outcome.summary["open_alerts"] == 0
    assert outcome.summary["live_trading"] is False
    rendered = outcome.path.read_text("utf-8")
    assert "AAPL" in rendered
    assert "Dossier pending" in rendered


def test_stage2_audit_reports_measurable_gaps_and_clean_global_invariants(
    tmp_path: Path,
) -> None:
    outcome = run_stage2_audit(tmp_path, watchlist_path=_watchlist(tmp_path))

    assert outcome.summary["status"] == "incomplete"
    assert outcome.summary["companies_passed"] == 0
    assert all(check["result"] == "pass" for check in outcome.summary["global_checks"])
    assert all(company["result"] == "incomplete" for company in outcome.summary["companies"])
    assert all(
        not company["checks"]["ten_year_price_history"]
        and not company["checks"]["corporate_actions_identified"]
        for company in outcome.summary["companies"]
    )
    assert outcome.report_path.exists()
    assert (outcome.artifact_dir / "audit.json").exists()
