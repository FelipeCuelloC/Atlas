from datetime import UTC, datetime

import pytest

from atlas_finance.lab import ledger
from atlas_finance.search_budget import project_search_budget


def test_failed_and_unfinished_portfolios_count_once_without_rewriting_history(tmp_path):
    for spec, phase in [("a", "intent"), ("a", "result"), ("b", "intent")]:
        ledger.append(
            tmp_path,
            {"spec_hash": spec, "phase": phase, "family": "portfolio"},
            now=datetime(2026, 10, 3, tzinfo=UTC),
        )
    original = ledger.ledger_path(tmp_path).read_bytes()
    budget = project_search_budget(tmp_path, declared=8, candidate_count=4)
    assert budget["lab_portfolio_trials"] == 2
    assert budget["effective_trials_lower_bound"] == 10
    assert budget["full_search_correction_available"] is False
    assert budget["deflated_sharpe_probability"] is None
    assert ledger.ledger_path(tmp_path).read_bytes() == original


def test_missing_lab_ledger_is_unknown_not_zero_certified(tmp_path):
    budget = project_search_budget(tmp_path, declared=8, candidate_count=4)
    assert budget["status"] == "search_history_unavailable"
    assert budget["effective_trials_lower_bound"] == 8


def test_corrupt_lab_chain_fails_closed(tmp_path):
    ledger.ledger_path(tmp_path).parent.mkdir()
    ledger.ledger_path(tmp_path).write_text("{}\n")
    with pytest.raises(ledger.LabLedgerError):
        project_search_budget(tmp_path, declared=8, candidate_count=4)
