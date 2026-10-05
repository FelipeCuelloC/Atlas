from datetime import UTC, date, datetime

import pytest

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.quality import Observation, continuity, validate


def test_quality_rejects_duplicate_conflict_wrong_units_future_and_nan():
    good = Observation("tes_cop_1y", date(2026, 9, 25), 12.42)
    validate([good], "tes", date(2026, 10, 4))
    for rows in (
        [good, good],
        [good, Observation(good.series, good.observed_on, 1)],
        [Observation(good.series, good.observed_on, 1242, "bps")],
        [Observation(good.series, date(2026, 10, 5), 12)],
        [Observation(good.series, good.observed_on, float("nan"))],
    ):
        with pytest.raises(FixedIncomeError):
            validate(rows, "tes", date(2026, 10, 4))
    validate([Observation("ipc_monthly", date(2026, 8, 31), -0.01)], "ipc", date(2026, 10, 4))


def test_business_absences_are_not_asserted_missing_without_official_holidays():
    result = continuity([date(2026, 9, 25), date(2026, 9, 29)], "daily_business")
    assert result == {
        "status": "calendar_unverified",
        "missing_count": 1,
        "missing": ["2026-09-28"],
    }
    assert continuity([date(2026, 1, 31), date(2026, 3, 31)], "monthly")["missing"] == ["2026-02"]


def store(tmp_path):
    from atlas_finance.fixed_income.store import FixedIncomeStore

    return FixedIncomeStore(tmp_path)


def test_removed_calendar_event_is_flagged_without_erasing_history(tmp_path):
    s = store(tmp_path)
    first = datetime(2026, 10, 4, 15, tzinfo=UTC)
    second = datetime(2026, 10, 4, 16, tzinfo=UTC)
    events = [{"event_id": k, "status": "scheduled"} for k in ("one", "two")]
    for raw, data, stamp in [(b"first", events, first), (b"second", events[1:], second)]:
        s.record(
            "banrep_calendar", raw, "https://www.banrep.gov.co/calendar", "v1", [], data, stamp
        )
    latest = {e["event_id"]: e for e in s.events()}
    assert latest["one"]["status"] == "not_in_latest_calendar"
    assert latest["two"]["status"] == "scheduled"
    assert len(s.batches()) == 2
    assert s.verify()["raw_files"] == 2


def test_return_to_prior_original_activates_it_without_losing_past_versions(tmp_path):
    s = store(tmp_path)
    stamps = [datetime(2026, 10, 4, h, tzinfo=UTC) for h in (15, 16, 17)]
    for raw, value, stamp in zip((b"A", b"B", b"A"), (9.25, 9.5, 9.25), stamps, strict=True):
        s.record(
            "policy",
            raw,
            "https://www.banrep.gov.co/policy",
            "v1",
            [Observation("policy_rate", date(2026, 10, 4), value)],
            [],
            stamp,
        )
    assert s.observations()[0]["value"] == 9.25
    assert s.observations(known_at=stamps[1])[0]["value"] == 9.5
    assert len(s.observations(history=True)) == 2
    for raw, events, stamp in zip(
        (b"A", b"B", b"A"),
        (
            [{"event_id": "one", "status": "scheduled"}],
            [{"event_id": "two", "status": "scheduled"}],
            [{"event_id": "one", "status": "scheduled"}],
        ),
        stamps,
        strict=True,
    ):
        s.record(
            "banrep_calendar", raw, "https://www.banrep.gov.co/calendar", "v1", [], events, stamp
        )
    assert {e["event_id"]: e["status"] for e in s.events()} == {
        "one": "scheduled",
        "two": "not_in_latest_calendar",
    }


def test_readonly_empty_status_does_not_create_runtime(tmp_path):
    root = tmp_path / "absent"
    result = store(root).observations()
    assert result == []
    assert not root.exists()


def test_revisions_are_append_only_idempotent_and_excluded_before_first_seen(tmp_path):
    s = store(tmp_path)
    day = date(2026, 9, 25)
    first = datetime(2026, 10, 4, 15, tzinfo=UTC)
    second = datetime(2026, 10, 5, 15, tzinfo=UTC)

    def save(raw, value, stamp):
        return s.record(
            "tes",
            raw,
            "https://suameca.banrep.gov.co/tes",
            "csv-v1",
            [Observation("tes_cop_1y", day, value)],
            [],
            stamp,
        )

    a = save(b"synthetic1", 12.42, first)
    repeat = save(b"synthetic1", 12.42, second)
    assert a["batch_id"] == repeat["batch_id"]
    assert repeat["inserted"] is False
    assert len(s.observations()) == 1
    assert s.observations(known_at=datetime(2026, 10, 3, tzinfo=UTC)) == []
    save(b"synthetic2", 12.5, second)
    assert s.observations(known_at=first)[0]["value"] == 12.42
    assert s.observations()[0]["value"] == 12.5
    assert len(s.observations(history=True)) == 2
    assert s.verify()["raw_files"] == 2


def test_raw_tampering_is_an_error_not_a_repair(tmp_path):
    s = store(tmp_path)
    s.record(
        "tes",
        b"synthetic",
        "https://suameca.banrep.gov.co/tes",
        "csv-v1",
        [Observation("tes_cop_1y", date(2026, 9, 25), 12)],
        [],
        datetime(2026, 10, 4, tzinfo=UTC),
    )
    raw = next((tmp_path / "fixed-income" / "raw").glob("*/source.bin"))
    raw.write_bytes(b"tampered")
    with pytest.raises(FixedIncomeError, match="integridad"):
        s.verify()
    assert raw.read_bytes() == b"tampered"


def test_invalid_batch_creates_no_database(tmp_path):
    s = store(tmp_path)
    with pytest.raises(FixedIncomeError):
        s.record("tes", b"synthetic", "", "csv-v1", [], [], datetime(2026, 10, 4, tzinfo=UTC))
    assert not (tmp_path / "fixed-income" / "fixed_income.duckdb").exists()


def test_failed_event_insert_rolls_back_entire_batch(tmp_path):
    s = store(tmp_path)
    event = {"event_id": "duplicate", "status": "scheduled"}
    with pytest.raises(FixedIncomeError):
        s.record(
            "banrep_calendar",
            b"synthetic",
            "https://www.banrep.gov.co/calendar",
            "v1",
            [],
            [event, event],
            datetime(2026, 10, 4, tzinfo=UTC),
        )
    assert s.batches() == []
    assert s.events() == []
    assert s.receipts() == []


def test_normalized_tampering_is_detected_even_if_original_is_intact(tmp_path):
    import duckdb

    s = store(tmp_path)
    s.record(
        "tes",
        b"synthetic",
        "https://suameca.banrep.gov.co/tes",
        "csv-v1",
        [Observation("tes_cop_1y", date(2026, 9, 25), 12)],
        [],
        datetime(2026, 10, 4, tzinfo=UTC),
    )
    with duckdb.connect(str(s.db)) as con:
        con.execute("UPDATE observations SET value=99")
    with pytest.raises(FixedIncomeError, match="integridad"):
        s.verify()
