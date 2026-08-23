from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest

from atlas_finance.quant.evidence import (
    EvidenceConfig,
    EvidenceConfigError,
    evaluate_statistical_evidence,
)
from atlas_finance.quant.validation import WalkForwardFold


def _config() -> EvidenceConfig:
    return EvidenceConfig(
        schema_version=1,
        policy="research_only_no_significance_or_selection_claim",
        cohort_id="test_cohort",
        registration_status="retrospective_not_preregistered",
        registered_at=datetime(2026, 8, 22, tzinfo=UTC),
        evaluation_start=date(2024, 1, 1),
        prior_exposure_to_results=True,
        primary_metric="oos_mean_daily_return",
        null_daily_mean=0.0,
        confidence_level=0.95,
        bootstrap_samples=200,
        block_size_sessions=2,
        random_seed=42,
        minimum_oos_observations=60,
        declared_total_trials=4,
        strategy_ids=("alpha", "beta"),
    )


def _folds() -> tuple[WalkForwardFold, ...]:
    return (
        WalkForwardFold(
            fold_id=1,
            train_start=date(2024, 1, 1),
            train_end=date(2024, 1, 9),
            test_start=date(2024, 1, 11),
            test_end=date(2024, 2, 14),
            train_sessions=9,
            test_sessions=35,
            purge_sessions=1,
            embargo_sessions=1,
            label_horizon_sessions=1,
        ),
        WalkForwardFold(
            fold_id=2,
            train_start=date(2024, 1, 1),
            train_end=date(2024, 2, 14),
            test_start=date(2024, 2, 16),
            test_end=date(2024, 3, 21),
            train_sessions=44,
            test_sessions=35,
            purge_sessions=1,
            embargo_sessions=1,
            label_horizon_sessions=1,
        ),
    )


def _equity(offset: float) -> pl.DataFrame:
    start = date(2024, 1, 1)
    dates = [start + timedelta(days=index) for index in range(85)]
    returns = [offset + ((index % 7) - 3) * 0.0005 for index in range(85)]
    return pl.DataFrame({"date": dates, "net_return": returns})


def test_evidence_is_deterministic_and_uses_only_test_windows() -> None:
    equity = {"alpha": _equity(0.001), "beta": _equity(0.0004)}

    first = evaluate_statistical_evidence(equity, folds=_folds(), config=_config())
    second = evaluate_statistical_evidence(equity, folds=_folds(), config=_config())

    assert first.summary.equals(second.summary)
    assert first.payload == second.payload
    assert set(first.oos_returns["sample_role"].to_list()) == {"out_of_sample_test"}
    assert first.oos_returns["fold_id"].n_unique() == 2
    assert first.payload["automatic_selection"] is None
    assert first.payload["statistical_significance_claim"] is None


def test_changes_outside_oos_windows_do_not_change_evidence() -> None:
    original = {"alpha": _equity(0.001), "beta": _equity(0.0004)}
    changed = {
        strategy_id: frame.with_columns(
            pl.when(pl.col("date") == date(2024, 1, 5))
            .then(pl.lit(0.90))
            .otherwise(pl.col("net_return"))
            .alias("net_return")
        )
        for strategy_id, frame in original.items()
    }

    first = evaluate_statistical_evidence(original, folds=_folds(), config=_config())
    second = evaluate_statistical_evidence(changed, folds=_folds(), config=_config())

    assert first.summary.equals(second.summary)
    assert first.payload["reality_check"] == second.payload["reality_check"]


def test_retrospective_cohort_cannot_claim_significance() -> None:
    result = evaluate_statistical_evidence(
        {"alpha": _equity(0.01), "beta": _equity(0.008)},
        folds=_folds(),
        config=_config(),
    )

    assert result.payload["registration"]["claim_status"] == "retrospective_diagnostic_only"
    assert result.payload["reality_check"]["claim_allowed"] is False
    assert result.summary["recommendation"].null_count() == result.summary.height


def test_joint_reality_check_aligns_only_common_dates() -> None:
    alpha = _equity(0.001)
    beta = _equity(0.0004).filter(pl.col("date") != date(2024, 1, 20))

    result = evaluate_statistical_evidence(
        {"alpha": alpha, "beta": beta}, folds=_folds(), config=_config()
    )

    assert result.payload["common_oos_observations"] == 69
    assert result.payload["reality_check"]["common_observations"] == 69


def test_late_prospective_registration_is_rejected() -> None:
    config = replace(
        _config(),
        registration_status="prospective_locked",
        prior_exposure_to_results=False,
        registered_at=datetime(2024, 1, 1, tzinfo=UTC),
    )

    with pytest.raises(EvidenceConfigError, match="must predate"):
        evaluate_statistical_evidence(
            {"alpha": _equity(0.001), "beta": _equity(0.0004)},
            folds=_folds(),
            config=config,
        )
