from __future__ import annotations

from datetime import date, timedelta

import polars as pl

from atlas_finance.quant.config import ValidationConfig
from atlas_finance.quant.validation import (
    WalkForwardFold,
    evaluate_folds,
    make_walk_forward_folds,
    validate_folds,
)


def test_walk_forward_folds_are_purged_and_embargoed() -> None:
    dates = [date(2020, 1, 1) + timedelta(days=index) for index in range(220)]
    config = ValidationConfig(
        minimum_train_sessions=60,
        test_sessions=30,
        purge_sessions=10,
        embargo_sessions=5,
        label_horizon_sessions=8,
    )

    folds = make_walk_forward_folds(dates, config=config)

    assert len(folds) >= 4
    assert validate_folds(folds) == []
    assert all(fold.train_end < fold.test_start for fold in folds)
    assert all(fold.purge_sessions >= fold.label_horizon_sessions for fold in folds)
    assert all(
        folds[index].test_start > folds[index - 1].test_end for index in range(1, len(folds))
    )


def test_fold_without_invested_observations_is_explicitly_insufficient() -> None:
    equity = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 3)],
            "net_return": [0.0, 0.0],
            "transaction_cost": [0.0, 0.0],
            "turnover": [0.0, 0.0],
            "invested_weight_start": [0.0, 0.0],
            "invested_weight_end": [0.0, 0.0],
        }
    )
    fold = WalkForwardFold(
        fold_id=1,
        train_start=date(2023, 1, 1),
        train_end=date(2023, 12, 1),
        test_start=date(2024, 1, 1),
        test_end=date(2024, 1, 31),
        train_sessions=250,
        test_sessions=2,
        purge_sessions=10,
        embargo_sessions=5,
        label_horizon_sessions=5,
    )

    metrics = evaluate_folds(equity, (fold,))

    assert metrics.row(0, named=True) == {
        "fold_id": 1,
        "status": "insufficient_data",
        "observations": 0,
    }
