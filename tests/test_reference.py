from datetime import UTC, date, datetime

import pytest

from atlas_finance import reference


def test_reference_seals_all_eligible_names_and_is_idempotent(tmp_path):
    source = {
        "forecast_id": "original",
        "source_decision_date": "2026-09-30",
        "holdings": [
            {"symbol": s, "target_weight": w} for s, w in [("AAA", 0.4), ("BBB", 0.3), ("CCC", 0.3)]
        ],
        "entry_cost_bps": 5,
    }
    now = datetime(2026, 10, 3, 12, tzinfo=UTC)
    record = reference.seal(
        tmp_path, source, ["AAA", "BBB", "CCC", "DDD"], now=now, source_hash="a" * 64
    )
    raw = reference.path(tmp_path).read_bytes()
    assert record["equal_weights"] == dict.fromkeys(["AAA", "BBB", "CCC", "DDD"], 0.25)
    assert record["sealed_at"] == now.isoformat()
    assert (
        reference.seal(
            tmp_path, source, ["DDD", "CCC", "BBB", "AAA"], now=now, source_hash="a" * 64
        )
        == record
    )
    assert reference.path(tmp_path).read_bytes() == raw


def test_reference_does_not_backfill_or_hide_missing_sessions(tmp_path):
    source = {
        "forecast_id": "original",
        "source_decision_date": "2026-09-30",
        "holdings": [{"symbol": s, "target_weight": 1 / 3} for s in ["A", "B", "C"]],
        "entry_cost_bps": 5,
    }
    reference.seal(
        tmp_path,
        source,
        ["A", "B", "C"],
        now=datetime(2026, 10, 3, 12, tzinfo=UTC),
        source_hash="a" * 64,
    )
    view = reference.status(tmp_path, now=datetime(2026, 10, 6, 21, tzinfo=UTC))
    assert view["pairs"][0]["missing_sessions"] == ["2026-10-05", "2026-10-06"]
    assert view["pairs"][0]["eligible_sessions"] == 0
    assert view["pairs"][0]["excess_return"] is None


def test_reference_entry_cost_and_drifting_weights(tmp_path):
    source = {
        "forecast_id": "original",
        "source_decision_date": "2026-09-30",
        "holdings": [
            {"symbol": "A", "target_weight": 0.4},
            {"symbol": "B", "target_weight": 0.3},
            {"symbol": "C", "target_weight": 0.3},
        ],
        "entry_cost_bps": 5,
    }
    pair = reference.seal(
        tmp_path,
        source,
        ["A", "B", "C", "D"],
        now=datetime(2026, 10, 3, 12, tzinfo=UTC),
        source_hash="a" * 64,
    )
    zero = dict.fromkeys(["A", "B", "C", "D"], 0.0)
    first = reference.capture(
        tmp_path,
        pair,
        date(2026, 10, 5),
        zero,
        now=datetime(2026, 10, 5, 21, tzinfo=UTC),
        sources={"hash": "x"},
    )
    assert first["primary_return"] == pytest.approx(-0.0005)
    second = reference.capture(
        tmp_path,
        pair,
        date(2026, 10, 6),
        {**zero, "A": 0.1},
        now=datetime(2026, 10, 6, 21, tzinfo=UTC),
        sources={"hash": "y"},
    )
    assert second["primary_return"] == pytest.approx(0.9995 * 1.04 - 1)
    assert second["equal_return"] == pytest.approx(0.9995 * 1.025 - 1)
    count = len(reference.read(tmp_path))
    reference.capture(
        tmp_path,
        pair,
        date(2026, 10, 6),
        {**zero, "A": 0.1},
        now=datetime(2026, 10, 6, 22, tzinfo=UTC),
        sources={"hash": "y"},
    )
    assert len(reference.read(tmp_path)) == count
    with pytest.raises(reference.ReferenceError, match="continuidad"):
        reference.capture(
            tmp_path,
            pair,
            date(2026, 10, 8),
            zero,
            now=datetime(2026, 10, 8, 21, tzinfo=UTC),
            sources={},
        )


def test_reference_rejects_changed_economics_and_late_capture(tmp_path):
    source = {
        "forecast_id": "original",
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
    with pytest.raises(reference.ReferenceError):
        reference.seal(
            tmp_path,
            source,
            ["A", "B", "C", "D"],
            now=datetime(2026, 10, 3, 12, tzinfo=UTC),
            source_hash="a" * 64,
        )
    with pytest.raises(reference.ReferenceError):
        reference.capture(
            tmp_path,
            pair,
            date(2026, 10, 5),
            dict.fromkeys(["A", "B", "C"], 0),
            now=datetime(2026, 10, 7, 21, tzinfo=UTC),
            sources={},
        )


def test_new_decision_does_not_stop_older_pairs_and_entry_is_not_maturity(tmp_path, monkeypatch):
    source = {
        "forecast_id": "one",
        "source_decision_date": "2026-09-30",
        "holdings": [{"symbol": s, "target_weight": 1 / 3} for s in ["A", "B", "C"]],
        "entry_cost_bps": 5,
    }
    first = reference.seal(
        tmp_path,
        source,
        ["A", "B", "C"],
        now=datetime(2026, 10, 3, 12, tzinfo=UTC),
        source_hash="a" * 64,
    )
    source2 = {**source, "forecast_id": "two", "source_decision_date": "2026-10-01"}
    reference.seal(
        tmp_path,
        source2,
        ["A", "B", "C"],
        now=datetime(2026, 10, 4, 12, tzinfo=UTC),
        source_hash="b" * 64,
    )
    monkeypatch.setattr(
        reference, "_returns_for_day", lambda *args: (dict.fromkeys(["A", "B", "C"], 0.0), {})
    )
    assert reference.capture_all(tmp_path, now=datetime(2026, 10, 5, 21, tzinfo=UTC)) == []
    pairs = reference.status(tmp_path, now=datetime(2026, 10, 5, 21, tzinfo=UTC))["pairs"]
    assert len(pairs) == 2
    assert all(p["eligible_sessions"] == 0 and p["entry_captured"] for p in pairs)
    reference.capture_all(tmp_path, now=datetime(2026, 10, 6, 21, tzinfo=UTC))
    assert all(
        p["eligible_sessions"] == 1
        for p in reference.status(tmp_path, now=datetime(2026, 10, 6, 21, tzinfo=UTC))["pairs"]
    )
    assert first["primary_weights"] == pairs[0]["primary_weights"]


def test_broken_pair_does_not_block_new_continuous_pair(tmp_path, monkeypatch):
    source = {
        "forecast_id": "one",
        "source_decision_date": "2026-09-30",
        "holdings": [{"symbol": s, "target_weight": 1 / 3} for s in ["A", "B", "C"]],
        "entry_cost_bps": 5,
    }
    reference.seal(
        tmp_path,
        source,
        ["A", "B", "C"],
        now=datetime(2026, 10, 3, 12, tzinfo=UTC),
        source_hash="a" * 64,
    )
    second = reference.seal(
        tmp_path,
        {**source, "forecast_id": "two", "source_decision_date": "2026-10-01"},
        ["A", "B", "C"],
        now=datetime(2026, 10, 5, 12, tzinfo=UTC),
        source_hash="b" * 64,
    )
    monkeypatch.setattr(
        reference, "_returns_for_day", lambda *args: (dict.fromkeys(["A", "B", "C"], 0.0), {})
    )
    errors = reference.capture_all(tmp_path, now=datetime(2026, 10, 6, 21, tzinfo=UTC))
    assert len(errors) == 1
    assert "continuidad" in errors[0]["error"]
    assert any(
        r["kind"] == "valuation" and r["pair_id"] == second["pair_id"]
        for r in reference.read(tmp_path)
    )
