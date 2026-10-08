from datetime import UTC, datetime, timedelta

import pytest
from test_tes_catalog import make_runtime

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.analytics.build import build
from atlas_finance.fixed_income.catalog.chain import ForecastLedgerError
from atlas_finance.fixed_income.catalog.source import load_analytics
from atlas_finance.fixed_income.forecasts import (
    add_forecast,
    brier,
    forecasts_payload,
    log_loss,
    resolve_due,
    uniform_brier,
    void_forecast,
)


def at(day, hour=15):
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


@pytest.fixture
def world(tmp_path):
    """Runtime whose latest analytics stops 30 business days before the full panel."""
    runtime, _, days = make_runtime(tmp_path, build_now=False)
    early = build(runtime, as_of=days[-30])
    return runtime, days, early


def rule(threshold, **extra):
    return {"series": "cop_10y", "op": ">", "threshold": threshold, **extra}


def issue(runtime, days, **overrides):
    args = {
        "question": "cop_10y por encima del umbral",
        "outcomes": ["si", "no"],
        "probabilities": [0.7, 0.3],
        "resolves_on": days[-20],
        "rule": rule(10.5),
        "now": at(days[-30]),
    }
    return add_forecast(runtime, **{**args, **overrides})


def test_known_brier_and_log_loss_values():
    assert brier([0.7, 0.3], 0) == pytest.approx(0.18)
    assert brier([0.7, 0.3], 1) == pytest.approx(0.98)
    assert brier([0.2, 0.5, 0.3], 1) == pytest.approx(0.38)
    assert brier([0.0, 1.0], 0) == pytest.approx(2.0)
    assert uniform_brier(2) == pytest.approx(0.5) and uniform_brier(4) == pytest.approx(0.75)
    assert log_loss([0.7, 0.3], 0) == pytest.approx(-__import__("math").log(0.7))
    assert log_loss([0.0, 1.0], 0) == pytest.approx(-__import__("math").log(1e-6))


def test_add_forecast_validations(world):
    runtime, days, early = world
    record = issue(runtime, days)
    assert record["data_cutoff"] == early["as_of"] == days[-30].isoformat()
    assert record["probabilities"] == [0.7, 0.3] and record["human_entered_probabilities"] is True
    assert record["recommendation"] is None and record["live_trading"] is False
    for bad in (
        {"probabilities": [0.6, 0.3]},
        {"probabilities": [1.2, -0.2]},
        {"probabilities": [0.5]},
        {"outcomes": ["si", "si"]},
        {"outcomes": ["si"], "probabilities": [1.0]},
        {"question": "  "},
        {"resolves_on": days[-30]},
        {"resolves_on": "no es fecha"},
        {"rule": {"series": "nada", "op": ">", "threshold": 1}},
        {"rule": {"series": "cop_10y", "op": "==", "threshold": 1}},
        {"rule": {"series": "cop_10y", "op": ">", "threshold": float("nan")}},
        {"rule": {"series": "cop_10y", "op": "between-buckets", "thresholds": [1, 2]}},
    ):
        with pytest.raises(FixedIncomeError):
            issue(runtime, days, **bad)
    with pytest.raises(FixedIncomeError):
        issue(runtime, days, outcomes=["a", "b", "c"], probabilities=[0.2, 0.3, 0.5])
    assert len(forecasts_payload(runtime)["forecasts"]) == 1


def test_requires_analytics(tmp_path):
    with pytest.raises(FixedIncomeError):
        add_forecast(
            tmp_path,
            question="q",
            outcomes=["a", "b"],
            probabilities=[0.5, 0.5],
            resolves_on="2030-01-01",
            rule=rule(1),
            now=datetime(2029, 1, 1, tzinfo=UTC),
        )


def test_cannot_resolve_early_and_stays_pending_without_data(world):
    runtime, days, _ = world
    fid = issue(runtime, days)["forecast_id"]
    # date has not passed
    result = resolve_due(runtime, now=at(days[-25]))
    assert result["resolved"] == [] and result["pending"][0]["forecast_id"] == fid
    # date has passed but analytics only reach days[-30]: no data yet
    late = resolve_due(runtime, now=at(days[-5]))
    assert late["resolved"] == [] and "datos hasta" in late["pending"][0]["reason"]
    payload = forecasts_payload(runtime)
    assert payload["forecasts"][0]["status"] == "issued" and payload["scoring"]["n_resolved"] == 0
    assert payload["scoring"]["mean_brier"] is None


def test_resolution_uses_data_on_or_before_date_and_is_idempotent(world):
    runtime, days, _ = world
    build(runtime)  # now analytics reach the end of the panel, beyond resolves_on
    ts = load_analytics(runtime).timeseries
    value = ts["series"]["cop_10y"][ts["dates"].index(days[-20].isoformat())]
    later = ts["series"]["cop_10y"][-1]
    assert value != later
    threshold = (value + later) / 2  # outcome differs if the later value were used
    fid = issue(runtime, days, rule=rule(threshold), now=at(days[-40]))["forecast_id"]
    assert resolve_due(runtime, now=at(days[-19]))["resolved"] == [fid]
    ledger = runtime / "fixed-income" / "ledgers" / "forecasts.jsonl"
    snapshot = ledger.read_bytes()
    assert resolve_due(runtime, now=at(days[-1]) + timedelta(days=10))["resolved"] == []
    assert ledger.read_bytes() == snapshot
    row = forecasts_payload(runtime)["forecasts"][0]
    expected = "si" if value > threshold else "no"
    assert row["status"] == "resolved" and row["outcome"] == expected
    assert row["evidence"]["value"] == pytest.approx(value)
    assert row["evidence"]["observed_on"] == days[-20].isoformat()
    assert row["evidence"]["analytics_build_id"] == load_analytics(runtime).build_id
    idx = 0 if expected == "si" else 1
    assert row["brier"] == pytest.approx(brier([0.7, 0.3], idx))
    scoring = forecasts_payload(runtime)["scoring"]
    assert scoring["n_resolved"] == 1 and scoring["mean_brier"] == pytest.approx(row["brier"])
    assert scoring["baseline_uniform_brier"] == pytest.approx(0.5)
    assert scoring["calibration"] is None and "20" in scoring["calibration_reason"]
    assert forecasts_payload(runtime)["recommendation"] is None


def test_categorical_buckets_barrier_rule_and_void(world):
    runtime, days, _ = world
    cat = issue(
        runtime,
        days,
        outcomes=["baja", "media", "alta"],
        probabilities=[0.2, 0.5, 0.3],
        rule={"series": "cop_10y", "op": "between-buckets", "thresholds": [0, 1000]},
        now=at(days[-40]),
    )["forecast_id"]
    barrier = issue(
        runtime,
        days,
        rule=rule(1000, date_rule="on_or_before"),
        question="toca un nivel imposible",
        now=at(days[-40]),
    )["forecast_id"]
    voided = issue(runtime, days, question="anulado", now=at(days[-40]))["forecast_id"]
    void_forecast(runtime, voided, "pregunta mal formulada", now=at(days[-39]))
    with pytest.raises(FixedIncomeError):
        void_forecast(runtime, voided, "otra vez")
    build(runtime)
    assert set(resolve_due(runtime, now=at(days[-19]))["resolved"]) == {cat, barrier}
    rows = {r["forecast_id"]: r for r in forecasts_payload(runtime)["forecasts"]}
    assert rows[cat]["outcome"] == "media" and rows[cat]["brier"] == pytest.approx(
        0.04 + 0.25 + 0.09
    )
    assert rows[barrier]["outcome"] == "no" and rows[barrier]["evidence"]["window_observations"] > 0
    assert rows[voided]["status"] == "void" and rows[voided]["brier"] is None
    scoring = forecasts_payload(runtime)["scoring"]
    assert scoring["n_resolved"] == 2 and scoring["n_void"] == 1


def test_ledger_tampering_is_detected(world):
    runtime, days, _ = world
    issue(runtime, days)
    issue(runtime, days, question="otra")
    ledger = runtime / "fixed-income" / "ledgers" / "forecasts.jsonl"
    text = ledger.read_text(encoding="utf-8")
    ledger.write_text(text.replace("0.7", "0.9", 1), encoding="utf-8")
    with pytest.raises(ForecastLedgerError):
        forecasts_payload(runtime)
    with pytest.raises(ForecastLedgerError):
        resolve_due(runtime, now=at(days[-1]))
    ledger.write_text(text, encoding="utf-8")
    lines = text.splitlines()
    ledger.write_text(lines[1] + "\n" + lines[0] + "\n", encoding="utf-8")
    with pytest.raises(ForecastLedgerError):
        forecasts_payload(runtime)
