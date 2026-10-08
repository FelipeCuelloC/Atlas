import json
import math

import numpy as np
import pytest

from atlas_finance.fixed_income.analytics import bonds, curve
from atlas_finance.fixed_income.analytics.conventions import (
    discount_factor,
    load_conventions,
    rate_from_discount_factor,
)
from atlas_finance.fixed_income.analytics.events import (
    event_study,
    policy_change_dates,
    upcoming_events,
)
from atlas_finance.fixed_income.analytics.metrics import breakeven, real_rate
from atlas_finance.fixed_income.analytics.scenarios import apply_shock, scenario_definitions
from atlas_finance.fixed_income.analytics.stats import pca, percentile_rank, zscore


def test_conventions_load_and_discount_roundtrip(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "zero_compounding": "effective_annual",
                "policy_rate_convention": "effective_annual",
                "coupon_frequency": 1,
                "day_count": "365_no_leap",
                "yield_convention": "effective_annual",
                "ns_tau_years": 2.0,
                "ns_tau_grid_years": [1.0, 2.0, 3.0],
                "stale_business_days": 5,
                "verified": False,
                "note": "x",
            }
        )
    )
    conv = load_conventions(path)
    assert conv.ns_tau_grid_years == (1.0, 2.0, 3.0) and conv.verified is False
    for comp in ("effective_annual", "continuous"):
        df = discount_factor(0.12, 7.5, comp)
        assert rate_from_discount_factor(df, 7.5, comp) == pytest.approx(0.12)
    assert discount_factor(0.1, 2) == pytest.approx(1 / 1.21)
    with pytest.raises(ValueError):
        discount_factor(0.1, 2, "simple")
    default = load_conventions()  # repository config
    assert default.zero_compounding == "effective_annual"


def test_forward_and_nelson_siegel_exact():
    assert curve.forward_rate(0.10, 1, 0.11, 2) == pytest.approx(1.11**2 / 1.10 - 1)
    assert curve.forward_rate(0.10, 1, 0.11, 2, "continuous") == pytest.approx(0.12)
    tenors, zeros = [1, 5, 10], [0.1242, 0.1290, 0.1306]
    for tau in (1.0, 2.0, 3.0):
        betas = curve.ns_fit_exact(tenors, zeros, tau)
        for t, z in zip(tenors, zeros, strict=True):
            assert curve.ns_zero(t, betas, tau) == pytest.approx(z, abs=1e-12)
            assert curve.interp_zero(t, tenors, zeros, tau=tau) == pytest.approx(z, abs=1e-12)
    assert curve.interp_zero(3, tenors, zeros, method="linear") == pytest.approx(
        0.1242 + (0.1290 - 0.1242) * 0.5
    )
    for bad in (0.99, 10.01):
        with pytest.raises(ValueError):
            curve.interp_zero(bad, tenors, zeros)
        with pytest.raises(ValueError):
            curve.interp_zero(bad, tenors, zeros, method="linear")


def test_par_yield_flat_and_ns_flat_curve():
    assert curve.par_yield(5, lambda t: 0.1) == pytest.approx(0.1)
    betas = curve.ns_fit_exact([1, 5, 10], [0.1, 0.1, 0.1], 2.0)
    assert betas[1] == pytest.approx(0) and betas[2] == pytest.approx(0)


def test_cashflows_and_accrued():
    flows = bonds.cashflows(0.10, 5)
    assert [t for t, _ in flows] == [1, 2, 3, 4, 5]
    assert flows[-1][1] == pytest.approx(110)
    semi = bonds.cashflows(0.10, 2.25, frequency=2)
    assert [t for t, _ in semi] == pytest.approx([0.25, 0.75, 1.25, 1.75, 2.25])
    price = bonds.price_from_yield(0.10, 2.25, 0.08, frequency=2)
    assert price["accrued"] == pytest.approx(100 * 0.10 / 2 * 0.5)
    assert price["clean"] == pytest.approx(price["dirty"] - price["accrued"])
    on_coupon = bonds.price_from_yield(0.10, 5, 0.08)
    assert on_coupon["accrued"] == 0 and on_coupon["clean"] == on_coupon["dirty"]
    mid = bonds.price_from_yield(0.12, 4.75, 0.12)
    assert mid["accrued"] == pytest.approx(12 * 0.25)


def test_price_yield_roundtrip_and_par():
    assert bonds.price_from_yield(0.09, 7, 0.09)["clean"] == pytest.approx(100)
    assert bonds.price_from_yield(0.0, 4, 0.1)["dirty"] == pytest.approx(100 / 1.1**4)
    for coupon, maturity, y in [(0.07, 8, 0.11), (0.12, 4.4, 0.09), (0.0, 10, 0.13)]:
        clean = bonds.price_from_yield(coupon, maturity, y)["clean"]
        assert bonds.yield_from_price(coupon, maturity, clean) == pytest.approx(y, abs=1e-10)
    with pytest.raises(ValueError):
        bonds.yield_from_price(0.1, 5, -1000)


def test_risk_formulas_and_bump():
    zero = bonds.risk(0.0, 7, 0.1)
    assert zero["macaulay"] == pytest.approx(7)
    assert zero["modified"] == pytest.approx(7 / 1.1)
    assert zero["convexity"] == pytest.approx(7 * 8 / 1.1**2)
    r = bonds.risk(0.12, 6, 0.12)
    dirty = bonds.price_from_yield(0.12, 6, 0.12)["dirty"]
    assert r["dv01"] == pytest.approx(r["modified"] * dirty / 1e4)
    assert r["dv01_bump"] == pytest.approx(r["dv01"], rel=1e-4)
    # second order: convexity matches the numeric second derivative / price
    h = 1e-4
    up = bonds.price_from_yield(0.12, 6, 0.12 + h)["dirty"]
    dn = bonds.price_from_yield(0.12, 6, 0.12 - h)["dirty"]
    assert (up + dn - 2 * dirty) / h**2 / dirty == pytest.approx(r["convexity"], rel=1e-4)


def test_price_from_curve():
    flat = lambda t: 0.1  # noqa: E731
    got = bonds.price_from_curve(0.08, 5, flat)
    assert got["dirty"] == pytest.approx(bonds.price_from_yield(0.08, 5, 0.1)["dirty"])
    # a flow before 1y uses the 1y zero held flat
    seen = []

    def spy(t):
        seen.append(t)
        return 0.1

    bonds.price_from_curve(0.08, 2.5, spy)
    assert min(seen) == 1.0
    with pytest.raises(ValueError):
        bonds.price_from_curve(0.08, 10.5, flat)


def test_stats():
    hist = np.array([1.0, 2.0, 3.0, 4.0, np.nan])
    assert percentile_rank(hist, 4.0) == pytest.approx(100.0)
    assert percentile_rank(hist, 2.5) == pytest.approx(50.0)
    assert math.isnan(percentile_rank(np.array([np.nan]), 1.0))
    assert zscore(np.array([1.0, 2.0, 3.0]), 3.0) == pytest.approx(1.0)
    assert math.isnan(zscore(np.array([2.0, 2.0]), 3.0))
    rng = np.random.default_rng(1)
    level = rng.normal(size=500)
    data = np.column_stack([level, level + 0.1 * rng.normal(size=500), rng.normal(size=500) * 0.1])
    out = pca(data)
    assert sum(out["explained"]) == pytest.approx(1.0)
    assert out["explained"][0] > 0.9 and out["n"] == 500
    assert pca(np.array([[1.0, 2.0]]))["explained"] == []


def test_shocks_and_scenarios():
    nodes = {1.0: 0.10, 5.0: 0.11, 10.0: 0.12}
    shocked = apply_shock(nodes, {1.0: 25, 10.0: -50})
    assert shocked == pytest.approx({1.0: 0.1025, 5.0: 0.11, 10.0: 0.1150})
    with pytest.raises(ValueError):
        apply_shock(nodes, {3.0: 10})
    ids = {s["id"] for s in scenario_definitions()}
    assert {"parallel_up_100", "parallel_down_25", "steepener_pivot_5y", "node_5_up_100"} <= ids
    twist = next(s for s in scenario_definitions() if s["id"] == "steepener_pivot_5y")
    assert twist["shocks_bp"] == {"1": -50, "5": 0, "10": 50}


def test_breakeven_and_real_rate():
    assert breakeven(0.12, 0.05) == pytest.approx(1.12 / 1.05 - 1)
    assert real_rate(0.12, 0.06) == pytest.approx(1.12 / 1.06 - 1)


def test_policy_changes_and_event_study():
    policy = [("2024-01-01", 5.0), ("2024-01-02", 5.0), ("2024-01-03", 5.25), ("2024-01-04", 5.0)]
    changes = policy_change_dates(policy)
    assert [(c["date"], c["direction"], round(c["change_bp"])) for c in changes] == [
        ("2024-01-03", "hike", 25),
        ("2024-01-04", "cut", -25),
    ]
    dates = [f"2024-01-{d:02d}" for d in range(1, 11)]
    level = np.arange(10, dtype=float)
    study = event_study(dates, {"x": level}, changes, windows=(1, 2))
    row = next(r for r in study["windows"] if r["window_days"] == 2 and r["direction"] == "hike")
    # base row = last date before 2024-01-03 (index 1); h=2 -> level[3]-level[1]
    assert row["mean_bp"] == 2.0 and row["n"] == 1 and row["t_stat"] is None
    assert study["n"] == 2 and study["n_hikes"] == 1
    json.dumps(study, allow_nan=False)


def test_upcoming_events_filters_removed_and_past():
    events = [
        {"event_id": "a", "event_date": "2026-10-01", "kind": "k", "title": "A"},
        {"event_id": "b", "event_date": "2026-09-01", "kind": "k", "title": "B"},
        {
            "event_id": "c",
            "event_date": "2026-11-01",
            "kind": "k",
            "title": "C",
            "status": "not_in_latest_calendar",
        },
    ]
    assert [e["label"] for e in upcoming_events(events, "2026-09-25")] == ["A"]
