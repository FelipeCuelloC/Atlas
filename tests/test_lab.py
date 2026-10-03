from __future__ import annotations

import json
import math
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pytest

from atlas_finance.frontend_data import AtlasReadModel
from atlas_finance.lab import estimators as est
from atlas_finance.lab import factory, findings, ledger
from atlas_finance.lab.data import load_panel, rolling_max, rolling_std, rolling_sum
from atlas_finance.lab.experiments import Context, Spec, backtest, signal
from atlas_finance.local_api import AtlasApiRouter

RNG = np.random.default_rng(20261003)


# ---- estimators against known answers ------------------------------------------------


def test_ols_recovers_coefficients_and_hac_widens_errors_under_autocorrelation() -> None:
    x = RNG.normal(size=4000)
    noise = np.zeros(4000)
    shocks = RNG.normal(scale=0.5, size=4000)
    for t in range(1, 4000):
        noise[t] = 0.8 * noise[t - 1] + shocks[t]
    y = 0.3 + 1.7 * x + noise

    robust = est.ols_hac(y, x)
    naive = est.ols_hac(y, x, lags=0)

    assert robust.coefficients[1] == pytest.approx(1.7, abs=0.05)
    assert robust.coefficients[0] == pytest.approx(0.3, abs=0.15)
    assert robust.standard_errors[0] > 1.5 * naive.standard_errors[0]
    assert robust.observations == 4000


def test_information_coefficient_detects_a_planted_signal_and_ignores_noise() -> None:
    truth = RNG.normal(size=(300, 12))
    forward = 0.02 * truth + RNG.normal(scale=0.01, size=truth.shape)

    planted = est.rank_information_coefficient(truth, forward)
    noise = est.rank_information_coefficient(RNG.normal(size=truth.shape), forward)
    spread = est.quantile_spread(truth, forward)
    sparse = est.rank_information_coefficient(truth[:, :3], forward[:, :3])

    assert np.nanmean(planted) > 0.8
    assert abs(est.mean_t_stat(noise)[1]) < 3
    assert est.mean_t_stat(planted)[1] > 20
    assert np.nanmean(spread) > 0.03
    assert np.isnan(sparse).all()  # fewer assets than the minimum


def test_diversification_reproduces_the_textbook_formula() -> None:
    # 20 % volatility, 0.3 correlation: 10 names give 12.2 %, and the floor is 11.0 %.
    n, s, c = 10, 0.20, 0.30
    covariance = s**2 * (c * np.ones((n, n)) + (1 - c) * np.eye(n))

    result = est.diversification(np.full(n, 1 / n), covariance)

    assert result["portfolio_volatility"] == pytest.approx(0.1217, abs=1e-4)
    assert result["equal_weight_formula_volatility"] == pytest.approx(0.1217, abs=1e-4)
    assert result["systematic_floor"] == pytest.approx(0.1095, abs=1e-4)
    assert result["effective_assets"] == pytest.approx(10.0)
    assert result["average_correlation"] == pytest.approx(0.30)


def test_ledoit_wolf_shrinks_noisy_samples_toward_the_truth() -> None:
    # The shrinkage target is a scaled identity, so that is the case it must improve.
    truth = 0.04 * np.eye(8)
    sample = RNG.multivariate_normal(np.zeros(8), truth, size=30)

    shrunk, intensity = est.ledoit_wolf(sample)
    raw = np.cov(sample.T, bias=True)

    assert 0 < intensity <= 1
    assert np.linalg.norm(shrunk - truth) < np.linalg.norm(raw - truth)
    assert np.linalg.cond(shrunk) < np.linalg.cond(raw)


def test_weighting_schemes_are_valid_and_favour_the_quiet_asset() -> None:
    volatility = np.array([0.10, 0.20, 0.40, 0.40])
    correlation = np.full((4, 4), 0.2) + 0.8 * np.eye(4)
    covariance = np.outer(volatility, volatility) * correlation

    for scheme in (
        est.inverse_volatility_weights,
        est.minimum_variance_weights,
        est.hierarchical_risk_parity_weights,
    ):
        weights = scheme(covariance)
        assert weights.sum() == pytest.approx(1.0)
        assert (weights >= -1e-9).all()
        assert weights[0] == weights.max()

    capped = est.cap_weights(np.array([0.7, 0.2, 0.1]), 0.4)
    assert capped.max() <= 0.4 + 1e-9 and capped.sum() == pytest.approx(1.0)
    assert est.cap_weights(np.array([0.9, 0.1]), 0.4) == pytest.approx([0.5, 0.5])


def test_garch_recovers_simulated_persistence() -> None:
    omega, alpha, beta = 2e-6, 0.08, 0.90
    returns = np.zeros(6000)
    variance = omega / (1 - alpha - beta)
    for t in range(6000):
        returns[t] = math.sqrt(variance) * RNG.normal()
        variance = omega + alpha * returns[t] ** 2 + beta * variance

    fit = est.garch11(returns)

    assert fit["alpha"] == pytest.approx(alpha, abs=0.03)
    assert fit["beta"] == pytest.approx(beta, abs=0.04)
    assert fit["persistence"] < 1
    with pytest.raises(ValueError, match="250"):
        est.garch11(returns[:100])


def test_engle_granger_separates_cointegrated_from_independent_walks() -> None:
    common = np.cumsum(RNG.normal(size=1500))
    paired = 2.0 * common + RNG.normal(scale=0.5, size=1500)
    stranger = np.cumsum(RNG.normal(size=1500))

    linked = est.engle_granger(paired, common)
    unlinked = est.engle_granger(stranger, common)

    assert linked["cointegrated_5pct"] is True
    assert linked["hedge_ratio"] == pytest.approx(2.0, abs=0.05)
    assert unlinked["cointegrated_5pct"] is False


def test_kalman_beta_tracks_a_regime_change_without_looking_ahead() -> None:
    market = RNG.normal(scale=0.01, size=2000)
    true_beta = np.where(np.arange(2000) < 1000, 0.5, 1.5)
    asset = true_beta * market + RNG.normal(scale=0.002, size=2000)

    path = est.kalman_beta(asset, market, drift=1e-4)
    truncated = est.kalman_beta(asset[:900], market[:900], drift=1e-4)

    assert path[950] == pytest.approx(0.5, abs=0.15)
    assert path[-1] == pytest.approx(1.5, abs=0.15)
    assert path[:900] == pytest.approx(truncated)  # the past never changes with new data


def test_cpcv_never_trains_inside_the_embargo() -> None:
    splits = est.combinatorial_purged_splits(1000, groups=10, test_groups=2, embargo=5)

    assert len(splits) == 45
    for train, test in splits:
        assert not set(train) & set(test)
        gaps = np.abs(train[:, None] - test[None, :]).min(axis=1)
        assert gaps.min() > 5
    covered = np.concatenate([test for _, test in splits])
    assert np.bincount(covered, minlength=1000).min() == 9  # each point is tested in 9 splits
    with pytest.raises(ValueError):
        est.combinatorial_purged_splits(10, groups=20)


def test_deflated_sharpe_falls_as_more_trials_are_declared() -> None:
    returns = RNG.normal(loc=0.0006, scale=0.01, size=2500)
    trial_sharpes = RNG.normal(scale=0.02, size=50)

    few = est.deflated_sharpe_probability(
        returns, benchmark_sharpe=est.expected_maximum_sharpe(trial_sharpes, 5)
    )
    many = est.deflated_sharpe_probability(
        returns, benchmark_sharpe=est.expected_maximum_sharpe(trial_sharpes, 500)
    )

    assert est.expected_maximum_sharpe(trial_sharpes, 500) > est.expected_maximum_sharpe(
        trial_sharpes, 5
    )
    assert 0 <= many < few <= 1


def test_rolling_windows_match_the_direct_computation() -> None:
    values = RNG.normal(size=(60, 3))
    values[10, 1] = np.nan

    assert rolling_sum(values, 5)[20, 0] == pytest.approx(values[16:21, 0].sum())
    assert rolling_std(values, 5)[20, 2] == pytest.approx(values[16:21, 2].std(ddof=1))
    assert rolling_max(values, 5)[20, 0] == pytest.approx(values[16:21, 0].max())
    assert np.isnan(rolling_sum(values, 5)[10:15, 1]).all()
    assert np.isfinite(rolling_sum(values, 5)[15, 1])
    assert np.isnan(rolling_sum(values, 5)[3]).all()


# ---- the factory on a synthetic warehouse --------------------------------------------

SYMBOLS = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]


def _runtime(root: Path, sessions: int = 900) -> Path:
    runtime = root / "runtime"
    (runtime / "data").mkdir(parents=True)
    rng = np.random.default_rng(7)
    start = date(2020, 1, 1)
    days = [start + timedelta(days=offset) for offset in range(sessions)]
    market = rng.normal(0.0004, 0.008, size=sessions)
    rows = []
    for index, symbol in enumerate(SYMBOLS):
        returns = market * (0.6 + 0.2 * index) + rng.normal(0, 0.006 + 0.002 * index, size=sessions)
        prices = 100 * np.cumprod(1 + returns)
        rows += [
            (symbol, day, float(price), float(price), 1_000_000)
            for day, price in zip(days, prices, strict=True)
        ]
    with duckdb.connect(str(runtime / "data" / "atlas.duckdb")) as connection:
        connection.execute(
            "CREATE TABLE market_prices_eod_latest (symbol VARCHAR, date DATE, close DOUBLE,"
            " adjusted_close DOUBLE, volume BIGINT)"
        )
        connection.executemany("INSERT INTO market_prices_eod_latest VALUES (?, ?, ?, ?, ?)", rows)
    return runtime


def _config(root: Path) -> tuple[Path, Path]:
    payload = json.loads(Path("config/research_lab.json").read_text(encoding="utf-8"))
    payload["signals"] = ["momentum_63", "low_volatility_63"]
    payload["ic_horizons_sessions"] = [21]
    payload["universes"] = ["watchlist"]
    payload["portfolio"]["top"] = [3]
    payload["portfolio"]["schemes"] = ["equal", "hierarchical_risk_parity"]
    payload["portfolio"]["rebalance_sessions"] = [21]
    payload["bar"]["minimum_observations"] = 252
    config = root / "research_lab.json"
    config.write_text(json.dumps(payload), encoding="utf-8")
    watchlist = root / "watchlist.json"
    watchlist.write_text(json.dumps({"tickers": SYMBOLS}), encoding="utf-8")
    return config, watchlist


def test_factory_runs_the_declared_space_once_and_records_every_attempt(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    config_path, watchlist = _config(tmp_path)
    config = factory.load_config(config_path)

    first = factory.run_batch(runtime, config, watchlist, maximum_trials=5)
    second = factory.run_batch(runtime, config, watchlist, maximum_trials=500)
    third = factory.run_batch(runtime, config, watchlist, maximum_trials=500)
    records = ledger.read_ledger(ledger.ledger_path(runtime))

    # 2 risk scans + 6 GARCH + 6 betas + 2 signal ICs + 4 portfolios; no quant run to refute.
    assert first["space"] == 20 and first["executed"] == 5 and first["pending"] == 15
    assert second["executed"] == 15 and second["pending"] == 0
    assert third["executed"] == 0  # same data: nothing is tried twice
    assert len(records) == 40 and ledger.distinct_specs(records) == 20
    assert [record["phase"] for record in records[:2]] == ["intent", "result"]
    assert all(record["recommendation"] is None for record in records)
    assert all(record["status"] == "ok" for record in ledger.results(records))

    summary = findings.build_findings(runtime, config.bar)
    assert summary["counts"]["portfolio_trials"] == 4
    assert summary["counts"]["distinct_experiments"] == 20
    assert len(summary["signals"]) == 2 and len(summary["risk"]["garch"]) == 6
    assert summary["risk"]["diversification"]["equal_weight"]["assets"] == 6
    # Random walks hold no skill, so nothing may be proposed.
    assert summary["proposals"] == [] and summary["recommendation"] is None
    assert all(row["reasons"] for row in summary["portfolios"])


def test_new_data_reopens_the_space_and_a_tampered_ledger_is_rejected(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    config_path, watchlist = _config(tmp_path)
    config = factory.load_config(config_path)
    factory.run_batch(runtime, config, watchlist, maximum_trials=500)
    with duckdb.connect(str(runtime / "data" / "atlas.duckdb")) as connection:
        connection.execute(
            "INSERT INTO market_prices_eod_latest SELECT symbol, date + 1, close * 1.01,"
            " adjusted_close * 1.01, volume FROM market_prices_eod_latest"
            " WHERE date = (SELECT max(date) FROM market_prices_eod_latest)"
        )

    again = factory.run_batch(runtime, config, watchlist, maximum_trials=3)
    records = ledger.read_ledger(ledger.ledger_path(runtime))

    assert again["executed"] == 3 and again["pending"] == 17
    assert ledger.distinct_specs(records) == 20  # same experiments, new data: not new trials

    path = ledger.ledger_path(runtime)
    path.write_text(path.read_text(encoding="utf-8").replace('"ok"', '"OK"', 1), encoding="utf-8")
    with pytest.raises(ledger.LabLedgerError):
        ledger.read_ledger(path)


def test_failed_trial_is_recorded_and_counted(tmp_path: Path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)
    config_path, watchlist = _config(tmp_path)
    config = factory.load_config(config_path)

    def explode(spec: Spec, context: Context) -> dict[str, object]:
        raise ValueError("boom")

    monkeypatch.setattr(factory, "run", explode)
    summary = factory.run_batch(runtime, config, watchlist, maximum_trials=2)
    records = ledger.results(ledger.read_ledger(ledger.ledger_path(runtime)))

    assert summary["failed"] == 2
    assert records[0]["status"] == "failed" and "boom" in records[0]["error"]
    assert findings.build_findings(runtime, config.bar)["counts"]["failed"] == 2


def test_backtest_trades_one_bar_late_and_respects_the_weight_cap(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    panel = load_panel(runtime)
    context = Context(
        panel, {"watchlist": SYMBOLS}, cost_bps=5.0, stress_cost_bps=25.0, weight_cap=0.4
    )
    mask = np.isfinite(panel.prices)
    scores = signal(context, "momentum_63")

    cheap, turnover, live = backtest(
        context, scores=scores, mask=mask, top=3, scheme="equal", rebalance=21, cost_bps=0.0
    )
    costly, _, _ = backtest(
        context, scores=scores, mask=mask, top=3, scheme="equal", rebalance=21, cost_bps=50.0
    )

    assert live == 273 + 2  # decided at 273, executed at the close of 274, earns from 275
    assert np.isnan(cheap[:live]).all() and np.isfinite(cheap[live:]).all()
    assert np.nansum(costly) < np.nansum(cheap) and turnover > 0
    truncated = Context(
        load_panel(runtime, as_of=date.fromisoformat(panel.dates[599])),
        {"watchlist": SYMBOLS},
        cost_bps=5.0,
        stress_cost_bps=25.0,
        weight_cap=0.4,
    )
    earlier, _, _ = backtest(
        truncated,
        scores=signal(truncated, "momentum_63"),
        mask=mask[:600],
        top=3,
        scheme="equal",
        rebalance=21,
        cost_bps=0.0,
    )
    # Returns up to a date do not change when later data is added.
    assert earlier[live:590] == pytest.approx(cheap[live:590])


def test_bar_and_configuration_guards(tmp_path: Path) -> None:
    bar = json.loads(Path("config/research_lab.json").read_text(encoding="utf-8"))["bar"]
    strong = {
        "common_observations": 3000,
        "alpha_t_stat": 4.0,
        "block_win_fraction": 0.8,
        "stress_alpha_annual": 0.03,
    }

    assert findings.apply_bar(strong, 0.99, bar) == []
    assert len(findings.apply_bar({**strong, "alpha_t_stat": 1.0}, 0.99, bar)) == 1
    assert len(findings.apply_bar(strong, 0.50, bar)) == 1
    assert len(findings.apply_bar({}, 0.0, bar)) == 5

    config_path, _ = _config(tmp_path)
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    payload["portfolio"]["weight_cap"] = 0.6
    config_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(factory.LabError, match="40 %"):
        factory.load_config(config_path)


def test_status_reports_a_dead_worker_as_stopped_and_api_exposes_the_lab(
    tmp_path: Path, monkeypatch
) -> None:
    runtime = _runtime(tmp_path)
    config_path, watchlist = _config(tmp_path)
    monkeypatch.setenv("ATLAS_CONFIG", str(tmp_path))
    assert factory.status(runtime)["state"] == "never_started"
    factory.run_batch(runtime, factory.load_config(config_path), watchlist, maximum_trials=3)

    factory.heartbeat(
        runtime, "running", current={"family": "risk", "name": "x"}, pending=4, space=9
    )
    alive = factory.status(runtime)
    beat = runtime / "state" / factory.HEARTBEAT_NAME
    payload = json.loads(beat.read_text(encoding="utf-8"))
    payload["pid"] = 2**22 + 4321
    beat.write_text(json.dumps(payload), encoding="utf-8")
    dead = factory.status(runtime)

    assert alive["state"] == "running" and alive["current"]["name"] == "x"
    assert dead["state"] == "stopped" and dead["current"] is None

    router = AtlasApiRouter(AtlasReadModel(runtime))
    activity = router.dispatch("/api/activity")
    lab_findings = router.dispatch("/api/lab/findings")
    trials = router.dispatch("/api/lab/trials", {"limit": ["2"]})
    assert activity.payload["lab"]["state"] == "stopped"
    assert lab_findings.status == 200 and lab_findings.payload["counts"]["results"] == 3
    assert len(trials.payload["trials"]) == 2 and trials.payload["count"] == 3
    assert "GET /api/lab/findings" in router.dispatch("/api").payload["endpoints"]
