"""Current search-history projection; sealed historical artifacts remain unchanged."""

from pathlib import Path
from typing import Any

from atlas_finance.lab import ledger


def project_search_budget(root: Path, *, declared: int, candidate_count: int) -> dict[str, Any]:
    if declared < candidate_count or candidate_count < 0:
        raise ValueError("El presupuesto declarado no puede ser menor que los candidatos.")
    records = ledger.read_ledger(ledger.ledger_path(root))
    trials = ledger.distinct_specs(records, family="portfolio")
    return {
        "schema_version": 1,
        "status": "incomplete_joint_search_history" if records else "search_history_unavailable",
        "declared_quant_trials": declared,
        "quant_candidate_count": candidate_count,
        "lab_portfolio_trials": trials,
        "effective_trials_lower_bound": declared + trials,
        "aggregation": "sum_disjoint_quant_budget_and_distinct_lab_portfolio_specs",
        "lab_chain_tip": records[-1]["record_hash"] if records else None,
        "full_search_correction_available": False,
        "deflated_sharpe_probability": None,
        "reason": "Faltan retornos OOS comunes de toda la familia de búsqueda. El conteo solo "
        "no permite reconstruir una corrección conjunta ni una probabilidad de ganar.",
        "scope": "current_read_only_projection_not_revision_of_sealed_forecasts",
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
