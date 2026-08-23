from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from atlas_finance.quant.universe import (
    UniverseConfigError,
    apply_universe_membership,
    load_universe_contract,
)


def _write_contract(tmp_path: Path, **overrides: object) -> Path:
    payload: dict[str, object] = {
        "schema_version": 1,
        "universe_id": "test_universe",
        "label": "Test universe",
        "membership_mode": "point_in_time_membership",
        "survivorship_controlled": True,
        "delistings_included": True,
        "research_policy": "diagnostic_only_no_investment_claim",
        "memberships": [
            {
                "symbol": "AAA",
                "valid_from": "2020-01-02",
                "valid_to": "2020-01-03",
                "observed_at": "2026-01-01",
                "source_reference": "fixture/index-membership.csv#AAA",
            },
            {
                "symbol": "BBB",
                "valid_from": "2020-01-03",
                "valid_to": None,
                "observed_at": "2026-01-01",
                "source_reference": "fixture/index-membership.csv#BBB",
            },
        ],
    }
    payload.update(overrides)
    path = tmp_path / "universe.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_point_in_time_membership_excludes_future_entrants_and_expired_members(
    tmp_path: Path,
) -> None:
    contract = load_universe_contract(_write_contract(tmp_path))
    features = pl.DataFrame(
        {
            "date": [
                date(2020, 1, 1),
                date(2020, 1, 2),
                date(2020, 1, 3),
                date(2020, 1, 4),
            ]
            * 2,
            "symbol": ["AAA"] * 4 + ["BBB"] * 4,
            "value": list(range(8)),
        }
    )

    result = apply_universe_membership(features, contract=contract)
    eligible = {
        (row["symbol"], row["date"]): row["universe_eligible"]
        for row in result.select("symbol", "date", "universe_eligible").iter_rows(named=True)
    }

    assert eligible[("AAA", date(2020, 1, 1))] is False
    assert eligible[("AAA", date(2020, 1, 2))] is True
    assert eligible[("AAA", date(2020, 1, 4))] is False
    assert eligible[("BBB", date(2020, 1, 2))] is False
    assert eligible[("BBB", date(2020, 1, 3))] is True
    assert contract.summary()["survivorship_controlled"] is True
    assert contract.summary()["investment_ready"] is False


def test_current_snapshot_is_explicitly_backfilled_not_survivorship_controlled(
    tmp_path: Path,
) -> None:
    path = _write_contract(
        tmp_path,
        membership_mode="current_snapshot_backfill",
        survivorship_controlled=False,
        delistings_included=False,
        memberships=[
            {
                "symbol": "AAA",
                "valid_from": None,
                "valid_to": None,
                "observed_at": "2026-01-01",
                "source_reference": "fixture/watchlist.json",
            }
        ],
    )
    contract = load_universe_contract(path)
    features = pl.DataFrame(
        {"date": [date(2000, 1, 1)], "symbol": ["AAA"], "value": [1.0]}
    )

    result = apply_universe_membership(features, contract=contract).row(0, named=True)

    assert result["universe_eligible"] is True
    assert result["universe_membership_evidence"] == "backfilled_current_snapshot"
    assert contract.backfilled_current_snapshot is True
    assert contract.contract_sha256 == contract.contract_sha256


def test_overlapping_intervals_are_rejected(tmp_path: Path) -> None:
    path = _write_contract(
        tmp_path,
        memberships=[
            {
                "symbol": "AAA",
                "valid_from": "2020-01-01",
                "valid_to": "2020-01-31",
                "observed_at": "2026-01-01",
                "source_reference": "fixture/a",
            },
            {
                "symbol": "AAA",
                "valid_from": "2020-01-31",
                "valid_to": None,
                "observed_at": "2026-01-01",
                "source_reference": "fixture/b",
            },
        ],
    )

    with pytest.raises(UniverseConfigError, match="overlapping"):
        load_universe_contract(path)


def test_current_snapshot_cannot_claim_survivorship_control(tmp_path: Path) -> None:
    path = _write_contract(
        tmp_path,
        membership_mode="current_snapshot_backfill",
        survivorship_controlled=True,
        delistings_included=True,
        memberships=[
            {
                "symbol": "AAA",
                "valid_from": None,
                "valid_to": None,
                "observed_at": "2026-01-01",
                "source_reference": "fixture/watchlist.json",
            }
        ],
    )

    with pytest.raises(UniverseConfigError, match="current snapshot"):
        load_universe_contract(path)
