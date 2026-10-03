from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from atlas_finance.quant.forward_validation import (
    ForwardValidationConfig,
    ForwardValidationError,
    commit_forward_record,
    prepare_forward_validation,
)


def _config() -> ForwardValidationConfig:
    return ForwardValidationConfig(
        schema_version=1,
        policy="research_only_append_only_no_orders",
        strategy_id="factor_momentum_low_volatility",
        horizons_sessions=(5, 10),
        entry_cost_bps=5.0,
        minimum_positions=2,
    )


def _portfolio(weight: float = 0.6) -> dict[str, object]:
    return {
        "status": "research_only",
        "decision_date": "2026-01-09",
        "positions": [
            {"symbol": "AAA", "target_weight": weight},
            {"symbol": "BBB", "target_weight": 1.0 - weight},
        ],
        "recommendation": None,
        "live_trading": False,
    }


def _features(*, late_return: float = 0.01, early_return: float = 0.01) -> pl.DataFrame:
    start = date(2026, 1, 1)
    rows = []
    for index in range(25):
        day = start + timedelta(days=index)
        value = early_return if day <= date(2026, 1, 10) else late_return
        for symbol in ("AAA", "BBB"):
            rows.append({"date": day, "symbol": symbol, "asset_return": value})
    return pl.DataFrame(rows)


def _prepare(
    ledger: Path,
    *,
    features: pl.DataFrame | None = None,
    portfolio: dict[str, object] | None = None,
    as_of: date = date(2026, 1, 20),
    data_sha256: str = "a" * 64,
):
    source = features if features is not None else _features()
    return prepare_forward_validation(
        ledger,
        source.filter(pl.col("date") <= as_of),
        latest_portfolio=portfolio if portfolio is not None else _portfolio(),
        as_of=as_of,
        issued_at=datetime.combine(as_of, datetime.min.time(), tzinfo=UTC),
        data_sha256=data_sha256,
        config=_config(),
    )


def test_forward_ledger_is_hash_chained_and_idempotent(tmp_path: Path) -> None:
    ledger = tmp_path / "forward.jsonl"
    first = _prepare(ledger)

    assert first.append_required is True
    commit_forward_record(first)
    second = _prepare(ledger)

    assert second.append_required is False
    assert second.payload["ledger_records"] == 1
    assert second.payload["chain_verified"] is True
    assert second.current_record["record_hash"] == first.current_record["record_hash"]


def test_identical_evidence_on_a_later_day_does_not_create_a_new_forecast(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "forward.jsonl"
    first = _prepare(ledger, as_of=date(2026, 1, 10))
    commit_forward_record(first)

    duplicate = _prepare(ledger, as_of=date(2026, 1, 11))
    changed_source = _prepare(
        ledger,
        as_of=date(2026, 1, 11),
        data_sha256="b" * 64,
    )

    assert duplicate.append_required is False
    assert duplicate.payload["duplicate_evidence_suppressed"] is True
    assert duplicate.payload["ledger_records"] == 1
    assert duplicate.current_record["forecast_id"] == first.current_record["forecast_id"]
    # A refreshed dataset on the same decision is the same bet, not a new forecast.
    assert changed_source.append_required is False
    assert changed_source.payload["duplicate_evidence_suppressed"] is True


def test_weight_drift_on_the_same_decision_does_not_create_a_new_forecast(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "forward.jsonl"
    commit_forward_record(_prepare(ledger, as_of=date(2026, 1, 10)))

    drifted = _prepare(
        ledger,
        as_of=date(2026, 1, 11),
        portfolio=_portfolio(weight=0.6 + 1e-13),
        data_sha256="b" * 64,
    )

    assert drifted.append_required is False
    assert drifted.payload["ledger_records"] == 1


def test_a_new_decision_date_creates_a_new_forecast(tmp_path: Path) -> None:
    ledger = tmp_path / "forward.jsonl"
    commit_forward_record(_prepare(ledger, as_of=date(2026, 1, 10)))
    later = {**_portfolio(), "decision_date": "2026-01-12"}

    result = _prepare(ledger, as_of=date(2026, 1, 13), portfolio=later)

    assert result.append_required is True
    assert result.payload["ledger_records"] == 2


def test_weight_above_the_forward_cap_is_never_sealed(tmp_path: Path) -> None:
    from dataclasses import replace

    ledger = tmp_path / "forward.jsonl"
    with pytest.raises(ForwardValidationError, match="cap"):
        prepare_forward_validation(
            ledger,
            _features().filter(pl.col("date") <= date(2026, 1, 10)),
            latest_portfolio=_portfolio(weight=0.6),
            as_of=date(2026, 1, 10),
            issued_at=datetime(2026, 1, 10, tzinfo=UTC),
            data_sha256="a" * 64,
            config=replace(_config(), maximum_position_weight=0.5),
        )
    assert not ledger.exists()


def test_only_sessions_after_issue_affect_completed_horizon(tmp_path: Path) -> None:
    ledger = tmp_path / "forward.jsonl"
    issued = _prepare(ledger, as_of=date(2026, 1, 10))
    commit_forward_record(issued)

    original = _prepare(ledger, as_of=date(2026, 1, 20))
    changed_early = _features(early_return=0.90)
    changed_late = changed_early.with_columns(
        pl.when(pl.col("date") > date(2026, 1, 15))
        .then(pl.lit(-0.75))
        .otherwise(pl.col("asset_return"))
        .alias("asset_return")
    )
    comparison = _prepare(ledger, features=changed_late, as_of=date(2026, 1, 20))

    first_five = original.evaluations.filter(
        (pl.col("sequence") == 1) & (pl.col("horizon_sessions") == 5)
    )
    changed_five = comparison.evaluations.filter(
        (pl.col("sequence") == 1) & (pl.col("horizon_sessions") == 5)
    )
    assert first_five["realized_return"].item() == changed_five["realized_return"].item()
    assert first_five["evaluation_start_date"].item() > date(2026, 1, 10)


def test_tampered_ledger_fails_closed(tmp_path: Path) -> None:
    ledger = tmp_path / "forward.jsonl"
    result = _prepare(ledger)
    commit_forward_record(result)
    ledger.write_text(ledger.read_text(encoding="utf-8").replace("AAA", "ZZZ"), encoding="utf-8")

    with pytest.raises(ForwardValidationError, match="record hash"):
        _prepare(ledger)


def test_same_day_forecast_cannot_be_replaced(tmp_path: Path) -> None:
    ledger = tmp_path / "forward.jsonl"
    first = _prepare(ledger)
    commit_forward_record(first)

    with pytest.raises(ForwardValidationError, match="replacement is forbidden"):
        _prepare(ledger, portfolio=_portfolio(weight=0.55))
