from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

import polars as pl

from atlas_finance.quant.config import ValidationConfig
from atlas_finance.quant.metrics import summarize_returns


@dataclass(frozen=True)
class WalkForwardFold:
    fold_id: int
    train_start: date
    train_end: date
    test_start: date
    test_end: date
    train_sessions: int
    test_sessions: int
    purge_sessions: int
    embargo_sessions: int
    label_horizon_sessions: int


def make_walk_forward_folds(
    dates: list[date], *, config: ValidationConfig
) -> tuple[WalkForwardFold, ...]:
    calendar = sorted(set(dates))
    gap = max(config.purge_sessions, config.label_horizon_sessions)
    test_start_index = config.minimum_train_sessions + gap
    folds: list[WalkForwardFold] = []
    while test_start_index < len(calendar):
        train_end_index = test_start_index - gap - 1
        test_end_index = min(test_start_index + config.test_sessions - 1, len(calendar) - 1)
        test_length = test_end_index - test_start_index + 1
        if test_length < max(21, config.test_sessions // 4):
            break
        folds.append(
            WalkForwardFold(
                fold_id=len(folds) + 1,
                train_start=calendar[0],
                train_end=calendar[train_end_index],
                test_start=calendar[test_start_index],
                test_end=calendar[test_end_index],
                train_sessions=train_end_index + 1,
                test_sessions=test_length,
                purge_sessions=gap,
                embargo_sessions=config.embargo_sessions,
                label_horizon_sessions=config.label_horizon_sessions,
            )
        )
        test_start_index = test_end_index + 1 + config.embargo_sessions
    return tuple(folds)


def folds_frame(folds: tuple[WalkForwardFold, ...]) -> pl.DataFrame:
    if not folds:
        return pl.DataFrame(
            schema={
                "fold_id": pl.Int64,
                "train_start": pl.Date,
                "train_end": pl.Date,
                "test_start": pl.Date,
                "test_end": pl.Date,
                "train_sessions": pl.Int64,
                "test_sessions": pl.Int64,
                "purge_sessions": pl.Int64,
                "embargo_sessions": pl.Int64,
                "label_horizon_sessions": pl.Int64,
            }
        )
    return pl.DataFrame([asdict(fold) for fold in folds])


def evaluate_folds(equity: pl.DataFrame, folds: tuple[WalkForwardFold, ...]) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for fold in folds:
        test = equity.filter(
            (pl.col("date") >= fold.test_start) & (pl.col("date") <= fold.test_end)
        )
        active = test.filter(
            (pl.col("invested_weight_start") > 1e-12)
            | (pl.col("invested_weight_end") > 1e-12)
            | (pl.col("transaction_cost") > 0)
        )
        metrics = (
            summarize_returns(
                test,
                return_column="net_return",
                cost_column="transaction_cost",
                turnover_column="turnover",
            )
            if not active.is_empty()
            else {"status": "insufficient_data", "observations": 0}
        )
        rows.append({"fold_id": fold.fold_id, **metrics})
    return pl.DataFrame(rows, strict=False) if rows else pl.DataFrame()


def validate_folds(folds: tuple[WalkForwardFold, ...]) -> list[str]:
    errors: list[str] = []
    previous: WalkForwardFold | None = None
    for fold in folds:
        if fold.train_end >= fold.test_start:
            errors.append(f"fold {fold.fold_id} training overlaps testing")
        if fold.purge_sessions < fold.label_horizon_sessions:
            errors.append(f"fold {fold.fold_id} purge is shorter than label horizon")
        if previous is not None:
            calendar_days = (fold.test_start - previous.test_end).days
            if calendar_days <= 0:
                errors.append(f"fold {fold.fold_id} overlaps the previous test")
        previous = fold
    return errors
