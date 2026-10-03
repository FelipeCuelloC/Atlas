"""Econometric estimators for the research lab. Pure functions over numpy arrays.

Implemented here rather than imported because Smart App Control blocks pandas (and with it
statsmodels) on the target machine; numpy and scipy load. Each estimator has a synthetic test
with a known answer.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np
from scipy import optimize, stats
from scipy.cluster import hierarchy
from scipy.spatial import distance

TRADING_DAYS = 252.0
EULER_MASCHERONI = 0.5772156649015329
# MacKinnon asymptotic critical values, Engle-Granger with two series and a constant.
ENGLE_GRANGER_CRITICAL = {"1%": -3.90, "5%": -3.34, "10%": -3.04}


@dataclass(frozen=True)
class Regression:
    coefficients: np.ndarray
    standard_errors: np.ndarray
    t_stats: np.ndarray
    r_squared: float
    observations: int
    lags: int


def newey_west_lags(observations: int) -> int:
    return max(1, int(math.floor(4.0 * (observations / 100.0) ** (2.0 / 9.0))))


def ols_hac(y: np.ndarray, x: np.ndarray, *, lags: int | None = None) -> Regression:
    """OLS with an intercept and Newey-West (Bartlett) standard errors.

    The first coefficient is the intercept. `x` may be one regressor or a matrix.
    """
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    if x.ndim == 1:
        x = x[:, None]
    keep = np.isfinite(y) & np.isfinite(x).all(axis=1)
    y, x = y[keep], x[keep]
    n = y.size
    design = np.column_stack([np.ones(n), x])
    k = design.shape[1]
    if n <= k + 1:
        raise ValueError("not enough observations for the regression")
    xtx_inv = np.linalg.pinv(design.T @ design)
    beta = xtx_inv @ design.T @ y
    residuals = y - design @ beta
    lags = newey_west_lags(n) if lags is None else lags
    scores = design * residuals[:, None]
    meat = scores.T @ scores
    for lag in range(1, lags + 1):
        weight = 1.0 - lag / (lags + 1.0)
        gamma = scores[lag:].T @ scores[:-lag]
        meat += weight * (gamma + gamma.T)
    covariance = xtx_inv @ meat @ xtx_inv * (n / (n - k))
    errors = np.sqrt(np.clip(np.diag(covariance), 0.0, None))
    total = float(((y - y.mean()) ** 2).sum())
    r_squared = 1.0 - float((residuals**2).sum()) / total if total > 0 else 0.0
    with np.errstate(divide="ignore", invalid="ignore"):
        t_stats = np.where(errors > 0, beta / errors, 0.0)
    return Regression(beta, errors, t_stats, r_squared, n, lags)


def mean_t_stat(values: np.ndarray, *, lags: int | None = None) -> tuple[float, float]:
    """Mean of a serially correlated series and its Newey-West t-statistic."""
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    n = values.size
    if n < 3:
        return float("nan"), float("nan")
    mean = float(values.mean())
    centered = values - mean
    lags = newey_west_lags(n) if lags is None else lags
    variance = float(centered @ centered) / n
    for lag in range(1, min(lags, n - 1) + 1):
        weight = 1.0 - lag / (lags + 1.0)
        variance += 2.0 * weight * float(centered[lag:] @ centered[:-lag]) / n
    if variance <= 0:
        return mean, float("nan")
    return mean, mean / math.sqrt(variance / n)


def rank_information_coefficient(
    signal: np.ndarray, forward_returns: np.ndarray, *, minimum_assets: int = 5
) -> np.ndarray:
    """Spearman correlation per date between a signal and the return that follows it.

    Both inputs are dates x assets with NaN where unavailable. Dates with fewer than
    `minimum_assets` valid pairs yield NaN.
    """
    result = np.full(signal.shape[0], np.nan)
    for row in range(signal.shape[0]):
        valid = np.isfinite(signal[row]) & np.isfinite(forward_returns[row])
        if valid.sum() < minimum_assets:
            continue
        left = stats.rankdata(signal[row, valid])
        right = stats.rankdata(forward_returns[row, valid])
        if left.std() == 0 or right.std() == 0:
            continue
        result[row] = float(np.corrcoef(left, right)[0, 1])
    return result


def quantile_spread(
    signal: np.ndarray, forward_returns: np.ndarray, *, fraction: float = 0.3
) -> np.ndarray:
    """Per date: mean forward return of the top fraction minus the bottom fraction."""
    result = np.full(signal.shape[0], np.nan)
    for row in range(signal.shape[0]):
        valid = np.isfinite(signal[row]) & np.isfinite(forward_returns[row])
        count = int(valid.sum())
        bucket = max(1, int(round(count * fraction)))
        if count < 2 * bucket or count < 4:
            continue
        order = np.argsort(signal[row, valid])
        returns = forward_returns[row, valid][order]
        result[row] = float(returns[-bucket:].mean() - returns[:bucket].mean())
    return result


def ledoit_wolf(returns: np.ndarray) -> tuple[np.ndarray, float]:
    """Covariance shrunk toward a scaled identity (Ledoit and Wolf, 2004).

    Returns the covariance and the shrinkage intensity in [0, 1].
    """
    x = np.asarray(returns, dtype=float)
    x = x - x.mean(axis=0)
    t, n = x.shape
    sample = x.T @ x / t
    mu = float(np.trace(sample)) / n
    delta = float(((sample - mu * np.eye(n)) ** 2).sum()) / n
    if delta <= 0:
        return sample, 0.0
    squared = x**2
    beta_bar = float((squared.T @ squared / t - sample**2).sum()) / (n * t)
    shrinkage = min(beta_bar, delta) / delta
    return shrinkage * mu * np.eye(n) + (1.0 - shrinkage) * sample, float(shrinkage)


def correlation_from_covariance(covariance: np.ndarray) -> np.ndarray:
    volatility = np.sqrt(np.diag(covariance))
    with np.errstate(divide="ignore", invalid="ignore"):
        correlation = covariance / np.outer(volatility, volatility)
    correlation = np.nan_to_num(correlation, nan=0.0)
    np.fill_diagonal(correlation, 1.0)
    return np.clip(correlation, -1.0, 1.0)


def inverse_volatility_weights(covariance: np.ndarray) -> np.ndarray:
    inverse = 1.0 / np.sqrt(np.diag(covariance))
    return inverse / inverse.sum()


def minimum_variance_weights(covariance: np.ndarray) -> np.ndarray:
    """Long-only minimum variance; solved numerically because of the sign constraint."""
    n = covariance.shape[0]
    start = np.full(n, 1.0 / n)
    solution = optimize.minimize(
        lambda w: float(w @ covariance @ w),
        start,
        jac=lambda w: 2.0 * covariance @ w,
        bounds=[(0.0, 1.0)] * n,
        constraints=({"type": "eq", "fun": lambda w: w.sum() - 1.0},),
        method="SLSQP",
    )
    weights = np.clip(solution.x if solution.success else start, 0.0, None)
    return weights / weights.sum()


def hierarchical_risk_parity_weights(covariance: np.ndarray) -> np.ndarray:
    """Lopez de Prado's HRP: cluster by correlation distance, then bisect by inverse variance."""
    n = covariance.shape[0]
    if n == 1:
        return np.ones(1)
    if n == 2:
        inverse_variance = 1.0 / np.diag(covariance)
        return inverse_variance / inverse_variance.sum()
    correlation = correlation_from_covariance(covariance)
    dist = np.sqrt(np.clip((1.0 - correlation) / 2.0, 0.0, None))
    linkage = hierarchy.linkage(distance.squareform(dist, checks=False), method="single")
    order = hierarchy.leaves_list(linkage)
    weights = np.ones(n)
    clusters = [list(order)]
    while clusters:
        cluster = clusters.pop()
        if len(cluster) < 2:
            continue
        half = len(cluster) // 2
        left, right = cluster[:half], cluster[half:]

        def cluster_variance(items: list[int]) -> float:
            block = covariance[np.ix_(items, items)]
            inverse = 1.0 / np.diag(block)
            w = inverse / inverse.sum()
            return float(w @ block @ w)

        left_variance, right_variance = cluster_variance(left), cluster_variance(right)
        alpha = 1.0 - left_variance / (left_variance + right_variance)
        weights[left] *= alpha
        weights[right] *= 1.0 - alpha
        clusters += [left, right]
    return weights / weights.sum()


def cap_weights(weights: np.ndarray, cap: float) -> np.ndarray:
    """Clip to a maximum weight and hand the excess to the uncapped names."""
    weights = np.asarray(weights, dtype=float).copy()
    if cap * weights.size < 1.0 - 1e-12:
        return np.full(weights.size, 1.0 / weights.size)
    for _ in range(weights.size):
        over = weights > cap + 1e-12
        if not over.any():
            break
        excess = float((weights[over] - cap).sum())
        weights[over] = cap
        free = weights < cap - 1e-12
        if not free.any():
            break
        weights[free] += excess * weights[free] / weights[free].sum()
    return weights / weights.sum()


def diversification(weights: np.ndarray, covariance: np.ndarray) -> dict[str, float]:
    """How much risk the portfolio removes, and how much it never can.

    With equal weights, equal volatility s and equal correlation c, portfolio volatility is
    s * sqrt(c + (1 - c) / N), which falls toward the floor s * sqrt(c) as N grows.
    """
    weights = np.asarray(weights, dtype=float)
    volatility = np.sqrt(np.diag(covariance))
    correlation = correlation_from_covariance(covariance)
    n = weights.size
    off_diagonal = correlation[~np.eye(n, dtype=bool)]
    average_correlation = float(off_diagonal.mean()) if n > 1 else 1.0
    average_volatility = float(volatility.mean())
    portfolio = float(math.sqrt(max(weights @ covariance @ weights, 0.0)))
    c = max(average_correlation, 0.0)
    return {
        "assets": float(n),
        "effective_assets": float(1.0 / (weights**2).sum()),
        "average_volatility": average_volatility,
        "average_correlation": average_correlation,
        "portfolio_volatility": portfolio,
        "equal_weight_formula_volatility": average_volatility * math.sqrt(c + (1.0 - c) / n),
        "systematic_floor": average_volatility * math.sqrt(c),
        "diversification_ratio": float(weights @ volatility) / portfolio if portfolio > 0 else 1.0,
    }


def garch11(returns: np.ndarray) -> dict[str, float]:
    """Gaussian GARCH(1,1) by maximum likelihood with variance targeting.

    sigma2[t] = omega + alpha * r[t-1]^2 + beta * sigma2[t-1]
    """
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    r = r - r.mean()
    n = r.size
    if n < 250:
        raise ValueError("GARCH needs at least 250 observations")
    sample_variance = float(r.var())
    squared = r**2

    def filter_variance(alpha: float, beta: float) -> np.ndarray:
        omega = sample_variance * (1.0 - alpha - beta)
        sigma2 = np.empty(n)
        sigma2[0] = sample_variance
        for t in range(1, n):
            sigma2[t] = omega + alpha * squared[t - 1] + beta * sigma2[t - 1]
        return sigma2

    def negative_log_likelihood(params: np.ndarray) -> float:
        alpha, beta = params
        if alpha < 0 or beta < 0 or alpha + beta >= 0.9999:
            return 1e12
        sigma2 = filter_variance(alpha, beta)
        return 0.5 * float(np.sum(np.log(sigma2) + squared / sigma2))

    best = None
    for start in ((0.05, 0.90), (0.10, 0.80), (0.15, 0.60)):
        attempt = optimize.minimize(
            negative_log_likelihood,
            np.array(start),
            method="L-BFGS-B",
            bounds=[(1e-6, 0.5), (1e-6, 0.9989)],
        )
        if best is None or attempt.fun < best.fun:
            best = attempt
    alpha, beta = (float(value) for value in best.x)
    sigma2 = filter_variance(alpha, beta)
    omega = sample_variance * (1.0 - alpha - beta)
    forecast = omega + alpha * squared[-1] + beta * sigma2[-1]
    persistence = alpha + beta
    return {
        "omega": omega,
        "alpha": alpha,
        "beta": beta,
        "persistence": persistence,
        "half_life_sessions": math.log(0.5) / math.log(persistence) if persistence > 0 else 0.0,
        "long_run_volatility": math.sqrt(sample_variance * TRADING_DAYS),
        "forecast_volatility": math.sqrt(forecast * TRADING_DAYS),
        "observations": float(n),
    }


def adf_t_stat(series: np.ndarray, *, lags: int = 1) -> float:
    """Augmented Dickey-Fuller t-statistic with a constant."""
    y = np.asarray(series, dtype=float)
    difference = np.diff(y)
    rows = difference.size - lags
    if rows < 20:
        raise ValueError("series too short for ADF")
    columns = [np.ones(rows), y[lags:-1]]
    for lag in range(1, lags + 1):
        columns.append(difference[lags - lag : -lag])
    design = np.column_stack(columns)
    target = difference[lags:]
    xtx_inv = np.linalg.pinv(design.T @ design)
    beta = xtx_inv @ design.T @ target
    residuals = target - design @ beta
    sigma2 = float(residuals @ residuals) / (rows - design.shape[1])
    return float(beta[1] / math.sqrt(sigma2 * xtx_inv[1, 1]))


def engle_granger(y: np.ndarray, x: np.ndarray, *, lags: int = 1) -> dict[str, float | bool]:
    """Two-step cointegration test: regress y on x, then ADF on the residual."""
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    keep = np.isfinite(y) & np.isfinite(x)
    y, x = y[keep], x[keep]
    design = np.column_stack([np.ones(y.size), x])
    beta = np.linalg.lstsq(design, y, rcond=None)[0]
    residual = y - design @ beta
    statistic = adf_t_stat(residual, lags=lags)
    rho = float(np.corrcoef(residual[1:], residual[:-1])[0, 1])
    return {
        "hedge_ratio": float(beta[1]),
        "adf_t_stat": statistic,
        "critical_5pct": ENGLE_GRANGER_CRITICAL["5%"],
        "cointegrated_5pct": bool(statistic < ENGLE_GRANGER_CRITICAL["5%"]),
        "half_life_sessions": math.log(0.5) / math.log(rho) if 0 < rho < 1 else float("inf"),
        "observations": float(y.size),
    }


def kalman_beta(y: np.ndarray, x: np.ndarray, *, drift: float = 1e-5) -> np.ndarray:
    """Time-varying beta of y on x as a random walk, filtered forward only.

    `drift` is the ratio of state noise to observation noise: larger means a faster beta.
    """
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    state, variance = 1.0, 1.0
    squares, seen = 0.0, 0
    path = np.full(y.size, np.nan)
    for t in range(y.size):
        variance += drift
        if np.isfinite(y[t]) and np.isfinite(x[t]):
            # Observation noise is the running mean square of y: only past and present data.
            squares += y[t] ** 2
            seen += 1
            observation_variance = squares / seen or 1.0
            innovation = y[t] - state * x[t]
            innovation_variance = x[t] ** 2 * variance + observation_variance
            gain = variance * x[t] / innovation_variance
            state += gain * innovation
            variance *= 1.0 - gain * x[t]
        path[t] = state
    return path


def combinatorial_purged_splits(
    observations: int, *, groups: int = 10, test_groups: int = 2, embargo: int = 0
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Combinatorial purged cross-validation (Lopez de Prado).

    Splits the timeline into contiguous groups and returns every choice of `test_groups` as
    a test set. Training indices within `embargo` observations of any test block are dropped,
    so a label that overlaps the test period cannot leak into training.
    """
    if not 1 <= test_groups < groups <= observations:
        raise ValueError("invalid CPCV configuration")
    edges = np.linspace(0, observations, groups + 1).astype(int)
    blocks = [np.arange(edges[i], edges[i + 1]) for i in range(groups)]
    splits = []
    for chosen in itertools.combinations(range(groups), test_groups):
        test = np.concatenate([blocks[i] for i in chosen])
        blocked = np.zeros(observations, dtype=bool)
        for i in chosen:
            low = max(0, edges[i] - embargo)
            high = min(observations, edges[i + 1] + embargo)
            blocked[low:high] = True
        splits.append((np.flatnonzero(~blocked), test))
    return splits


def sharpe(returns: np.ndarray) -> float:
    """Daily (not annualized) Sharpe with a zero risk-free rate."""
    returns = np.asarray(returns, dtype=float)
    returns = returns[np.isfinite(returns)]
    deviation = returns.std(ddof=1) if returns.size > 1 else 0.0
    return float(returns.mean() / deviation) if deviation > 0 else 0.0


def expected_maximum_sharpe(sharpes: np.ndarray, trials: int) -> float:
    """Sharpe the best of `trials` unskilled strategies is expected to show by luck."""
    sharpes = np.asarray(sharpes, dtype=float)
    if sharpes.size < 2 or trials <= 1:
        return 0.0
    dispersion = float(sharpes.std(ddof=1))
    return dispersion * (
        (1.0 - EULER_MASCHERONI) * stats.norm.ppf(1.0 - 1.0 / trials)
        + EULER_MASCHERONI * stats.norm.ppf(1.0 - 1.0 / (trials * math.e))
    )


def deflated_sharpe_probability(returns: np.ndarray, *, benchmark_sharpe: float) -> float:
    """Probability that the true Sharpe exceeds `benchmark_sharpe` (Bailey, Lopez de Prado).

    Accounts for sample length, skewness and fat tails. Pass the expected maximum Sharpe of
    the trials as the benchmark to deflate for multiple testing.
    """
    returns = np.asarray(returns, dtype=float)
    returns = returns[np.isfinite(returns)]
    if returns.size < 30:
        return 0.0
    return deflated_sharpe_from_moments(
        sharpe(returns),
        observations=returns.size,
        skewness=float(stats.skew(returns)),
        kurtosis=float(stats.kurtosis(returns, fisher=False)),
        benchmark_sharpe=benchmark_sharpe,
    )


def deflated_sharpe_from_moments(
    estimate: float,
    *,
    observations: int,
    skewness: float,
    kurtosis: float,
    benchmark_sharpe: float,
) -> float:
    """Same test from stored moments, so the trial count can grow after a trial was run."""
    denominator = 1.0 - skewness * estimate + (kurtosis - 1.0) / 4.0 * estimate**2
    if observations < 30 or denominator <= 0:
        return 0.0
    z_score = (estimate - benchmark_sharpe) * math.sqrt(observations - 1) / math.sqrt(denominator)
    return float(stats.norm.cdf(z_score))


def max_drawdown(returns: np.ndarray) -> float:
    equity = np.cumprod(1.0 + np.nan_to_num(np.asarray(returns, dtype=float)))
    peak = np.maximum.accumulate(equity)
    return float((equity / peak - 1.0).min()) if equity.size else 0.0
