from datetime import UTC, date, datetime

import polars as pl
import pytest

from atlas_finance import reference
from atlas_finance.storage import Warehouse


def test_reference_uses_observed_vintage_and_never_uses_future_prices(tmp_path):
    warehouse = Warehouse(tmp_path / "data" / "atlas.duckdb")
    warehouse.initialize()
    rows = []
    for symbol in ["A", "B", "C"]:
        for day, value in [(5, 100.0), (6, 110.0), (7, 500.0)]:
            rows.append(
                {
                    "symbol": symbol,
                    "date": date(2026, 10, day),
                    "open": value,
                    "high": value,
                    "low": value,
                    "close": value,
                    "adjusted_close": value,
                    "volume": 1000,
                    "dividend_amount": 0.0,
                    "split_coefficient": 1.0,
                    "currency": "USD",
                    "price_basis": "adjusted_and_raw",
                    "provider": "fixture",
                    "source": "offline_test",
                    "source_url": "https://example.invalid",
                    "source_hash": f"{day:064x}",
                    "observed_at": datetime(2026, 10, day, 21, tzinfo=UTC),
                    "availability_policy": "next_bar",
                }
            )
    warehouse.write_market_prices_eod(pl.DataFrame(rows))
    source = {
        "forecast_id": "one",
        "source_decision_date": "2026-09-30",
        "holdings": [{"symbol": s, "target_weight": 1 / 3} for s in ["A", "B", "C"]],
        "entry_cost_bps": 5,
    }
    pair = reference.seal(
        tmp_path,
        source,
        ["A", "B", "C"],
        now=datetime(2026, 10, 3, 12, tzinfo=UTC),
        source_hash="a" * 64,
    )
    returns, evidence = reference._returns_for_day(
        tmp_path, pair, date(2026, 10, 6), datetime(2026, 10, 6, 22, tzinfo=UTC)
    )
    assert all(r == pytest.approx(0.1) for r in returns.values())
    assert "2026-10-07" not in str(evidence)
    with pytest.raises(reference.ReferenceError):
        reference._returns_for_day(
            tmp_path, pair, date(2026, 10, 7), datetime(2026, 10, 6, 22, tzinfo=UTC)
        )
