from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import NormalDist
from typing import Any

import polars as pl

from atlas_finance.quant.validation import WalkForwardFold

EVIDENCE_POLICY = "research_only_no_significance_or_selection_claim"
REGISTRATION_STATUSES = {"retrospective_not_preregistered", "prospective_locked"}
PRIMARY_METRIC = "oos_mean_daily_return"
EULER_MASCHERONI = 0.5772156649015329


class EvidenceConfigError(ValueError):
    """Raised when the statistical evidence contract is unsafe or inconsistent."""


@dataclass(frozen=True)
class EvidenceConfig:
    schema_version: int
    policy: str
    cohort_id: str
    registration_status: str
    registered_at: datetime
    evaluation_start: date
    prior_exposure_to_results: bool
    primary_metric: str
    null_daily_mean: float
    confidence_level: float
    bootstrap_samples: int
    block_size_sessions: int
    random_seed: int
    minimum_oos_observations: int
    declared_total_trials: int
    strategy_ids: tuple[str, ...]

    @property
    def prospective(self) -> bool:
        return self.registration_status == "prospective_locked"

    @property
    def contract_sha256(self) -> str:
        canonical = json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["registered_at"] = self.registered_at.isoformat()
        payload["evaluation_start"] = self.evaluation_start.isoformat()
        payload["strategy_ids"] = list(self.strategy_ids)
        return payload


@dataclass(frozen=True)
class EvidenceResult:
    oos_returns: pl.DataFrame
    summary: pl.DataFrame
    payload: dict[str, object]


def load_evidence_config(path: Path) -> EvidenceConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        registered_at = datetime.fromisoformat(str(payload["registered_at"]).replace("Z", "+00:00"))
        config = EvidenceConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            cohort_id=str(payload["cohort_id"]),
            registration_status=str(payload["registration_status"]),
            registered_at=registered_at,
            evaluation_start=date.fromisoformat(str(payload["evaluation_start"])),
            prior_exposure_to_results=bool(payload["prior_exposure_to_results"]),
            primary_metric=str(payload["primary_metric"]),
            null_daily_mean=float(payload["null_daily_mean"]),
            confidence_level=float(payload["confidence_level"]),
            bootstrap_samples=int(payload["bootstrap_samples"]),
            block_size_sessions=int(payload["block_size_sessions"]),
            random_seed=int(payload["random_seed"]),
            minimum_oos_observations=int(payload["minimum_oos_observations"]),
            declared_total_trials=int(payload["declared_total_trials"]),
            strategy_ids=tuple(str(value) for value in payload["strategy_ids"]),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise EvidenceConfigError(f"invalid evidence config {path}: {exc}") from exc
    _validate_config(config)
    return config


def evaluate_statistical_evidence(
    equity_by_strategy: dict[str, pl.DataFrame],
    *,
    folds: tuple[WalkForwardFold, ...],
    config: EvidenceConfig,
) -> EvidenceResult:
    _validate_config(config)
    if set(equity_by_strategy) != set(config.strategy_ids):
        raise EvidenceConfigError(
            "evidence strategies must exactly match the configured evaluation cohort"
        )
    if not folds:
        raise EvidenceConfigError("statistical evidence requires at least one OOS fold")

    oos_returns = _extract_oos_returns(equity_by_strategy, folds=folds)
    series_by_strategy = _return_series(oos_returns, config.strategy_ids)
    daily_sharpes = {
        strategy_id: _daily_sharpe(values)
        for strategy_id, values in series_by_strategy.items()
        if len(values) >= config.minimum_oos_observations
    }
    deflated_benchmark = _deflated_sharpe_benchmark(
        list(daily_sharpes.values()), trials=config.declared_total_trials
    )

    rows: list[dict[str, object]] = []
    for strategy_id in config.strategy_ids:
        frame = oos_returns.filter(pl.col("strategy_id") == strategy_id).sort("date")
        values = [float(value) for value in frame["net_return"].to_list()]
        if len(values) < config.minimum_oos_observations:
            rows.append(_insufficient_row(strategy_id, observations=len(values)))
            continue
        metrics = _return_metrics(values)
        bootstrap = _bootstrap_intervals(values, strategy_id=strategy_id, config=config)
        daily_sharpe = float(metrics["daily_sharpe"])
        skewness = float(metrics["skewness"])
        kurtosis = float(metrics["kurtosis"])
        rows.append(
            {
                "strategy_id": strategy_id,
                "status": "complete",
                "oos_observations": len(values),
                "oos_folds": frame["fold_id"].n_unique(),
                "oos_start_date": frame["date"].min(),
                "oos_end_date": frame["date"].max(),
                "annualized_geometric_return": metrics["annualized_geometric_return"],
                "annualized_volatility": metrics["annualized_volatility"],
                "sharpe_zero_risk_free": metrics["sharpe_zero_risk_free"],
                "return_ci_lower": bootstrap["return_ci_lower"],
                "return_ci_upper": bootstrap["return_ci_upper"],
                "sharpe_ci_lower": bootstrap["sharpe_ci_lower"],
                "sharpe_ci_upper": bootstrap["sharpe_ci_upper"],
                "skewness": skewness,
                "kurtosis": kurtosis,
                "probabilistic_sharpe_vs_zero": _probabilistic_sharpe(
                    daily_sharpe,
                    benchmark=0.0,
                    observations=len(values),
                    skewness=skewness,
                    kurtosis=kurtosis,
                ),
                "deflated_sharpe_benchmark_annualized": deflated_benchmark
                * math.sqrt(252.0),
                "deflated_sharpe_probability": _probabilistic_sharpe(
                    daily_sharpe,
                    benchmark=deflated_benchmark,
                    observations=len(values),
                    skewness=skewness,
                    kurtosis=kurtosis,
                ),
                "automatic_selection": None,
                "recommendation": None,
            }
        )
    summary = pl.DataFrame(rows, strict=False, infer_schema_length=None)
    common_dates, aligned_series = _aligned_return_series(oos_returns, config.strategy_ids)
    reality_check = _reality_check(aligned_series, config=config)
    complete = summary.filter(pl.col("status") == "complete")
    payload: dict[str, object] = {
        "schema_version": 1,
        "status": "complete" if complete.height == len(config.strategy_ids) else "partial",
        "policy": config.policy,
        "cohort": config.to_dict(),
        "registration": {
            "status": config.registration_status,
            "prospective": config.prospective,
            "prior_exposure_to_results": config.prior_exposure_to_results,
            "claim_status": (
                "prospective_diagnostic" if config.prospective else "retrospective_diagnostic_only"
            ),
        },
        "method": {
            "returns": "purged walk-forward test windows only",
            "bootstrap": "deterministic circular moving-block bootstrap",
            "multiple_testing": "White-style max-mean reality check on centered joint returns",
            "deflated_sharpe": "cross-candidate expected maximum Sharpe diagnostic",
            "annualization_sessions": 252,
        },
        "oos_folds": len(folds),
        "oos_rows": oos_returns.height,
        "common_oos_observations": len(common_dates),
        "complete_strategies": complete.height,
        "deflated_sharpe_benchmark_annualized": deflated_benchmark * math.sqrt(252.0),
        "reality_check": reality_check,
        "statistical_significance_claim": None,
        "automatic_selection": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
        "limitations": [
            "The current cohort is retrospective and was defined after prior exposure to results.",
            "Bootstrap and Sharpe diagnostics do not prove stationarity or future performance.",
            "The declared trial budget cannot recover undocumented experiments run elsewhere.",
            "The candidate returns share the same small, survivorship-biased pilot universe.",
        ],
    }
    return EvidenceResult(oos_returns=oos_returns, summary=summary, payload=payload)


def _extract_oos_returns(
    equity_by_strategy: dict[str, pl.DataFrame],
    *,
    folds: tuple[WalkForwardFold, ...],
) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for strategy_id in sorted(equity_by_strategy):
        equity = equity_by_strategy[strategy_id]
        missing = sorted({"date", "net_return"}.difference(equity.columns))
        if missing:
            raise EvidenceConfigError(
                f"strategy {strategy_id} equity is missing columns: {missing}"
            )
        if equity["date"].n_unique() != equity.height:
            raise EvidenceConfigError(f"strategy {strategy_id} equity has duplicate dates")
        for row in equity.select("date", "net_return").sort("date").iter_rows(named=True):
            observation_date = row["date"]
            value = float(row["net_return"])
            if not math.isfinite(value) or value <= -1.0:
                raise EvidenceConfigError(f"strategy {strategy_id} has invalid return")
            fold_id = next(
                (
                    fold.fold_id
                    for fold in folds
                    if fold.test_start <= observation_date <= fold.test_end
                ),
                None,
            )
            if fold_id is not None:
                rows.append(
                    {
                        "date": observation_date,
                        "fold_id": fold_id,
                        "strategy_id": strategy_id,
                        "net_return": value,
                        "sample_role": "out_of_sample_test",
                    }
                )
    if not rows:
        return pl.DataFrame(
            schema={
                "date": pl.Date,
                "fold_id": pl.Int64,
                "strategy_id": pl.String,
                "net_return": pl.Float64,
                "sample_role": pl.String,
            }
        )
    return pl.DataFrame(rows, strict=False).sort("strategy_id", "date")


def _return_series(
    oos_returns: pl.DataFrame, strategy_ids: tuple[str, ...]
) -> dict[str, list[float]]:
    return {
        strategy_id: [
            float(value)
            for value in oos_returns.filter(pl.col("strategy_id") == strategy_id)
            .sort("date")["net_return"]
            .to_list()
        ]
        for strategy_id in strategy_ids
    }


def _return_metrics(values: list[float]) -> dict[str, float]:
    mean = statistics.fmean(values)
    daily_std = statistics.stdev(values)
    daily_sharpe = mean / daily_std if daily_std > 0 else 0.0
    log_growth = sum(math.log1p(value) for value in values)
    skewness, kurtosis = _standardized_moments(values, mean=mean)
    return {
        "daily_sharpe": daily_sharpe,
        "annualized_geometric_return": math.exp(log_growth * 252.0 / len(values)) - 1.0,
        "annualized_volatility": daily_std * math.sqrt(252.0),
        "sharpe_zero_risk_free": daily_sharpe * math.sqrt(252.0),
        "skewness": skewness,
        "kurtosis": kurtosis,
    }


def _daily_sharpe(values: list[float]) -> float:
    std = statistics.stdev(values)
    return statistics.fmean(values) / std if std > 0 else 0.0


def _standardized_moments(values: list[float], *, mean: float) -> tuple[float, float]:
    centered = [value - mean for value in values]
    second = statistics.fmean(value**2 for value in centered)
    if second <= 0:
        return 0.0, 3.0
    skewness = statistics.fmean(value**3 for value in centered) / second**1.5
    kurtosis = statistics.fmean(value**4 for value in centered) / second**2
    return skewness, kurtosis


def _probabilistic_sharpe(
    estimate: float,
    *,
    benchmark: float,
    observations: int,
    skewness: float,
    kurtosis: float,
) -> float:
    denominator = 1.0 - skewness * estimate + ((kurtosis - 1.0) / 4.0) * estimate**2
    if denominator <= 0 or observations < 2:
        return 0.5
    z_score = (estimate - benchmark) * math.sqrt(observations - 1) / math.sqrt(denominator)
    return min(max(NormalDist().cdf(z_score), 0.0), 1.0)


def _deflated_sharpe_benchmark(sharpes: list[float], *, trials: int) -> float:
    if len(sharpes) < 2 or trials <= 1:
        return 0.0
    dispersion = statistics.stdev(sharpes)
    if dispersion <= 0:
        return 0.0
    normal = NormalDist()
    expected_maximum = (
        (1.0 - EULER_MASCHERONI) * normal.inv_cdf(1.0 - 1.0 / trials)
        + EULER_MASCHERONI * normal.inv_cdf(1.0 - 1.0 / (trials * math.e))
    )
    return dispersion * expected_maximum


def _bootstrap_intervals(
    values: list[float],
    *,
    strategy_id: str,
    config: EvidenceConfig,
) -> dict[str, float]:
    rng = random.Random(_derived_seed(config.random_seed, strategy_id))
    annual_returns: list[float] = []
    sharpes: list[float] = []
    for _ in range(config.bootstrap_samples):
        indices = _circular_block_indices(
            len(values), block_size=config.block_size_sessions, rng=rng
        )
        sample = [values[index] for index in indices]
        log_growth = sum(math.log1p(value) for value in sample)
        annual_returns.append(math.exp(log_growth * 252.0 / len(sample)) - 1.0)
        sharpes.append(_daily_sharpe(sample) * math.sqrt(252.0))
    tail = (1.0 - config.confidence_level) / 2.0
    return {
        "return_ci_lower": _quantile(annual_returns, tail),
        "return_ci_upper": _quantile(annual_returns, 1.0 - tail),
        "sharpe_ci_lower": _quantile(sharpes, tail),
        "sharpe_ci_upper": _quantile(sharpes, 1.0 - tail),
    }


def _reality_check(
    series_by_strategy: dict[str, list[float]], *, config: EvidenceConfig
) -> dict[str, object]:
    lengths = {len(values) for values in series_by_strategy.values()}
    if (
        len(lengths) != 1
        or not lengths
        or min(lengths) < config.minimum_oos_observations
    ):
        return {
            "status": "insufficient_common_data",
            "p_value": None,
            "threshold_crossed": None,
            "claim_allowed": False,
        }
    observations = next(iter(lengths))
    means = {
        strategy_id: statistics.fmean(values)
        for strategy_id, values in series_by_strategy.items()
    }
    observed_maximum = max(means.values()) - config.null_daily_mean
    centered = {
        strategy_id: [value - means[strategy_id] for value in values]
        for strategy_id, values in series_by_strategy.items()
    }
    rng = random.Random(_derived_seed(config.random_seed, "joint_reality_check"))
    exceedances = 0
    for _ in range(config.bootstrap_samples):
        indices = _circular_block_indices(
            observations, block_size=config.block_size_sessions, rng=rng
        )
        null_maximum = max(
            statistics.fmean(values[index] for index in indices)
            for values in centered.values()
        )
        if null_maximum >= observed_maximum:
            exceedances += 1
    p_value = (exceedances + 1.0) / (config.bootstrap_samples + 1.0)
    alpha = 1.0 - config.confidence_level
    return {
        "status": "complete",
        "p_value": p_value,
        "confidence_level": config.confidence_level,
        "threshold_crossed": p_value < alpha,
        "claim_allowed": bool(config.prospective and not config.prior_exposure_to_results),
        "observed_max_mean_daily_return": observed_maximum,
        "common_observations": observations,
        "candidate_count": len(series_by_strategy),
        "declared_total_trials": config.declared_total_trials,
    }


def _circular_block_indices(
    observations: int, *, block_size: int, rng: random.Random
) -> list[int]:
    indices: list[int] = []
    while len(indices) < observations:
        start = rng.randrange(observations)
        indices.extend((start + offset) % observations for offset in range(block_size))
    return indices[:observations]


def _quantile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = probability * (len(ordered) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def _derived_seed(seed: int, label: str) -> int:
    digest = hashlib.sha256(f"{seed}:{label}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def _aligned_return_series(
    oos_returns: pl.DataFrame, strategy_ids: tuple[str, ...]
) -> tuple[set[date], dict[str, list[float]]]:
    rows_by_strategy = {
        strategy_id: {
            row["date"]: float(row["net_return"])
            for row in oos_returns.filter(pl.col("strategy_id") == strategy_id)
            .select("date", "net_return")
            .iter_rows(named=True)
        }
        for strategy_id in strategy_ids
    }
    date_sets = [set(rows) for rows in rows_by_strategy.values()]
    common_dates = set.intersection(*date_sets) if date_sets else set()
    calendar = sorted(common_dates)
    return common_dates, {
        strategy_id: [rows_by_strategy[strategy_id][day] for day in calendar]
        for strategy_id in strategy_ids
    }


def _insufficient_row(strategy_id: str, *, observations: int) -> dict[str, object]:
    return {
        "strategy_id": strategy_id,
        "status": "insufficient_data",
        "oos_observations": observations,
        "oos_folds": 0,
        "automatic_selection": None,
        "recommendation": None,
    }


def _validate_config(config: EvidenceConfig) -> None:
    if config.schema_version != 1:
        raise EvidenceConfigError("only evidence schema_version 1 is supported")
    if config.policy != EVIDENCE_POLICY:
        raise EvidenceConfigError(f"policy must be {EVIDENCE_POLICY}")
    if not config.cohort_id or len(config.cohort_id) > 80:
        raise EvidenceConfigError("cohort_id must be present and at most 80 characters")
    if config.registration_status not in REGISTRATION_STATUSES:
        raise EvidenceConfigError("unsupported registration_status")
    if config.registered_at.tzinfo is None or config.registered_at.utcoffset() is None:
        raise EvidenceConfigError("registered_at must be timezone-aware")
    registered_utc = config.registered_at.astimezone(UTC)
    evaluation_start = datetime.combine(config.evaluation_start, datetime.min.time(), tzinfo=UTC)
    if config.prospective:
        if config.prior_exposure_to_results:
            raise EvidenceConfigError("a prospective cohort cannot declare prior result exposure")
        if registered_utc >= evaluation_start:
            raise EvidenceConfigError("prospective registration must predate the evaluation window")
    elif not config.prior_exposure_to_results:
        raise EvidenceConfigError("retrospective cohorts must disclose prior result exposure")
    if config.primary_metric != PRIMARY_METRIC:
        raise EvidenceConfigError(f"primary_metric must be {PRIMARY_METRIC}")
    if not -0.01 <= config.null_daily_mean <= 0.01:
        raise EvidenceConfigError("null_daily_mean is outside the supported diagnostic range")
    if not 0.80 <= config.confidence_level <= 0.999:
        raise EvidenceConfigError("confidence_level must be in [0.80, 0.999]")
    if not 200 <= config.bootstrap_samples <= 10_000:
        raise EvidenceConfigError("bootstrap_samples must be between 200 and 10000")
    if not 2 <= config.block_size_sessions <= 252:
        raise EvidenceConfigError("block_size_sessions must be between 2 and 252")
    if config.minimum_oos_observations < max(60, config.block_size_sessions * 3):
        raise EvidenceConfigError("minimum_oos_observations is too short for the block size")
    if not 1 <= config.declared_total_trials <= 100:
        raise EvidenceConfigError("declared_total_trials must be between 1 and 100")
    if len(config.strategy_ids) < 2 or len(set(config.strategy_ids)) != len(
        config.strategy_ids
    ):
        raise EvidenceConfigError("strategy_ids must contain at least two unique candidates")
    if config.declared_total_trials < len(config.strategy_ids):
        raise EvidenceConfigError("declared_total_trials cannot be below the cohort size")
