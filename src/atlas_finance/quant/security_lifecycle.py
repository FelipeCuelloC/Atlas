from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime

import polars as pl

from atlas_finance.quant.universe import (
    RESEARCH_POLICY,
    UniverseContract,
    UniverseMembership,
)

LIFECYCLE_POLICY = "verified_listing_lifecycle_with_explicit_exit_close"


class SecurityLifecycleError(ValueError):
    """Raised when lifecycle evidence cannot support survivorship-controlled research."""


@dataclass(frozen=True)
class LifecycleAudit:
    status: str
    checks: tuple[dict[str, object], ...]
    active_rows: int
    delisted_rows: int
    exit_rows: int
    missing_exit_symbols: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return self.status == "complete"

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "status": self.status,
            "policy": LIFECYCLE_POLICY,
            "active_rows": self.active_rows,
            "delisted_rows": self.delisted_rows,
            "exit_rows": self.exit_rows,
            "missing_exit_symbols": list(self.missing_exit_symbols),
            "checks": list(self.checks),
            "survivorship_controlled": self.passed,
            "recommendation": None,
            "investment_ready": False,
            "live_trading": False,
        }


@dataclass(frozen=True)
class SecurityLifecyclePackage:
    lifecycles: pl.DataFrame
    exit_returns: pl.DataFrame
    universe: UniverseContract
    audit: LifecycleAudit

    @property
    def package_sha256(self) -> str:
        payload = {
            "lifecycles": self.lifecycles.write_csv(),
            "exit_returns": self.exit_returns.write_csv(),
            "universe": self.universe.to_dict(),
            "audit": self.audit.to_dict(),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(canonical).hexdigest()

    def summary(self) -> dict[str, object]:
        return {
            **self.audit.to_dict(),
            "universe": self.universe.summary(),
            "package_sha256": self.package_sha256,
            "adjustment_vintage_policy": (
                "source_hash and observed_at identify the provider snapshot used by this package"
            ),
            "exit_return_policy": (
                "final adjusted close-to-close return on or before the declared delisting date"
            ),
        }


def build_security_lifecycle_package(
    active: pl.DataFrame,
    delisted: pl.DataFrame,
    prices: pl.DataFrame,
    *,
    universe_id: str,
    label: str,
    analysis_start: date,
    analysis_end: date,
    symbols: set[str] | None = None,
    maximum_exit_gap_days: int = 10,
) -> SecurityLifecyclePackage:
    if analysis_start > analysis_end:
        raise SecurityLifecycleError("analysis_start cannot be after analysis_end")
    if maximum_exit_gap_days < 0:
        raise SecurityLifecycleError("maximum_exit_gap_days cannot be negative")
    _validate_listing_frame(active, expected_status="active")
    _validate_listing_frame(delisted, expected_status="delisted")
    _validate_price_frame(prices)

    selected = {value.strip().upper() for value in symbols} if symbols is not None else None
    lifecycles = pl.concat([active, delisted], how="vertical_relaxed")
    if selected is not None:
        lifecycles = lifecycles.filter(pl.col("symbol").is_in(sorted(selected)))
        prices = prices.filter(pl.col("symbol").is_in(sorted(selected)))
    lifecycles = lifecycles.filter(
        pl.col("listing_date").is_not_null()
        & (pl.col("listing_date") <= pl.lit(analysis_end))
        & (
            pl.col("delisting_date").is_null()
            | (pl.col("delisting_date") >= pl.lit(analysis_start))
        )
    ).sort(["symbol", "listing_date"])
    if lifecycles.is_empty():
        raise SecurityLifecycleError("no lifecycle rows overlap the requested analysis window")

    _reject_cross_snapshot_conflicts(lifecycles)
    exit_returns = derive_exit_returns(
        lifecycles,
        prices,
        analysis_start=analysis_start,
        analysis_end=analysis_end,
        maximum_exit_gap_days=maximum_exit_gap_days,
    )
    audit = audit_security_lifecycle(
        lifecycles,
        exit_returns,
        prices,
        analysis_start=analysis_start,
        analysis_end=analysis_end,
    )
    universe = _build_universe(
        lifecycles,
        exit_returns=exit_returns,
        universe_id=universe_id,
        label=label,
        survivorship_controlled=audit.passed,
    )
    return SecurityLifecyclePackage(lifecycles, exit_returns, universe, audit)


def derive_exit_returns(
    lifecycles: pl.DataFrame,
    prices: pl.DataFrame,
    *,
    analysis_start: date,
    analysis_end: date,
    maximum_exit_gap_days: int,
) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    candidates = lifecycles.filter(
        pl.col("delisting_date").is_not_null()
        & (pl.col("delisting_date") >= pl.lit(analysis_start))
        & (pl.col("delisting_date") <= pl.lit(analysis_end))
    )
    for lifecycle in candidates.iter_rows(named=True):
        symbol = str(lifecycle["symbol"])
        delisting_date = lifecycle["delisting_date"]
        listing_date = lifecycle["listing_date"]
        available = prices.filter(
            (pl.col("symbol") == symbol)
            & (pl.col("date") >= pl.lit(listing_date))
            & (pl.col("date") <= pl.lit(delisting_date))
        ).sort("date")
        status = "complete"
        reason: str | None = None
        if available.height < 2:
            status = "missing_exit_prices"
            reason = "fewer than two verified prices exist on or before delisting"
            last_row = previous_row = None
        else:
            last_row = available.row(-1, named=True)
            previous_row = available.row(-2, named=True)
            gap_days = (delisting_date - last_row["date"]).days
            if gap_days > maximum_exit_gap_days:
                status = "stale_exit_price"
                reason = f"last verified close is {gap_days} calendar days before delisting"
        rows.append(
            {
                "symbol": symbol,
                "listing_date": listing_date,
                "delisting_date": delisting_date,
                "last_trade_date": last_row["date"] if last_row else None,
                "previous_trade_date": previous_row["date"] if previous_row else None,
                "exit_raw_close": float(last_row["raw_close"]) if last_row else None,
                "exit_adjusted_close": float(last_row["price"]) if last_row else None,
                "previous_adjusted_close": (
                    float(previous_row["price"]) if previous_row else None
                ),
                "exit_return": (
                    float(last_row["price"]) / float(previous_row["price"]) - 1.0
                    if last_row and previous_row
                    else None
                ),
                "exit_gap_days": (
                    (delisting_date - last_row["date"]).days if last_row else None
                ),
                "price_provider": str(last_row["provider"]) if last_row else None,
                "price_source_hash": str(last_row["source_hash"]) if last_row else None,
                "price_observed_at": last_row["observed_at"] if last_row else None,
                "lifecycle_source_hash": str(lifecycle["source_hash"]),
                "status": status,
                "reason": reason,
                "liquidation_policy": "last_verified_close_on_or_before_delisting",
                "recommendation": None,
            }
        )
    return (
        pl.DataFrame(rows, strict=False, infer_schema_length=None).sort(
            ["delisting_date", "symbol"]
        )
        if rows
        else _empty_exit_returns()
    )


def audit_security_lifecycle(
    lifecycles: pl.DataFrame,
    exit_returns: pl.DataFrame,
    prices: pl.DataFrame,
    *,
    analysis_start: date,
    analysis_end: date,
) -> LifecycleAudit:
    active = lifecycles.filter(pl.col("status") == "active")
    delisted = lifecycles.filter(pl.col("status") == "delisted")
    exits_in_window = delisted.filter(
        (pl.col("delisting_date") >= pl.lit(analysis_start))
        & (pl.col("delisting_date") <= pl.lit(analysis_end))
    )
    complete_exits = exit_returns.filter(pl.col("status") == "complete")
    expected_keys = {
        (str(row[0]), row[1])
        for row in exits_in_window.select("symbol", "listing_date").iter_rows()
    }
    complete_keys = {
        (str(row[0]), row[1])
        for row in complete_exits.select("symbol", "listing_date").iter_rows()
    }
    missing = tuple(sorted(symbol for symbol, _ in expected_keys.difference(complete_keys)))
    lifecycle_hashes = lifecycles["source_hash"].n_unique()
    price_hashes = prices["source_hash"].n_unique() if not prices.is_empty() else 0
    checks = (
        _check("active_state_present", active.height > 0, f"{active.height} active rows"),
        _check(
            "delisted_state_present", delisted.height > 0, f"{delisted.height} delisted rows"
        ),
        _check(
            "exit_return_coverage",
            expected_keys == complete_keys,
            f"{len(complete_keys)}/{len(expected_keys)} exits have verified terminal returns",
        ),
        _check(
            "immutable_lifecycle_sources",
            lifecycle_hashes >= 2,
            f"{lifecycle_hashes} distinct active/delisted source hashes",
        ),
        _check(
            "immutable_price_vintage",
            price_hashes > 0,
            f"{price_hashes} price snapshot hashes identify the adjustment vintage",
        ),
        _check(
            "no_future_lifecycle",
            bool(
                lifecycles.filter(pl.col("listing_date") > pl.lit(analysis_end)).is_empty()
            ),
            "all included lifecycles overlap the declared analysis window",
        ),
    )
    return LifecycleAudit(
        status="complete" if all(bool(item["passed"]) for item in checks) else "failed",
        checks=checks,
        active_rows=active.height,
        delisted_rows=delisted.height,
        exit_rows=complete_exits.height,
        missing_exit_symbols=missing,
    )


def select_price_vintage(prices: pl.DataFrame, *, knowledge_cutoff: datetime) -> pl.DataFrame:
    """Select the newest immutable provider snapshot known by the experiment cutoff."""

    _validate_price_frame(prices)
    eligible = prices.filter(pl.col("observed_at") <= pl.lit(knowledge_cutoff))
    if eligible.is_empty():
        raise SecurityLifecycleError("no price vintage was observed by the knowledge cutoff")
    selected = (
        eligible.sort(["symbol", "date", "observed_at", "source_hash"])
        .unique(subset=["symbol", "date"], keep="last")
        .sort(["symbol", "date"])
    )
    if selected.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
        raise SecurityLifecycleError("price vintage selection produced duplicate dates")
    return selected


def _build_universe(
    lifecycles: pl.DataFrame,
    *,
    exit_returns: pl.DataFrame,
    universe_id: str,
    label: str,
    survivorship_controlled: bool,
) -> UniverseContract:
    exit_by_identity = {
        (str(row["symbol"]), row["listing_date"]): row["last_trade_date"]
        for row in exit_returns.filter(pl.col("status") == "complete").iter_rows(named=True)
    }
    memberships = tuple(
        UniverseMembership(
            symbol=str(row["symbol"]),
            valid_from=row["listing_date"],
            valid_to=exit_by_identity.get(
                (str(row["symbol"]), row["listing_date"]), row["delisting_date"]
            ),
            observed_at=row["observed_at"].date(),
            source_reference=str(row["source_reference"]),
        )
        for row in lifecycles.iter_rows(named=True)
    )
    return UniverseContract(
        schema_version=1,
        universe_id=universe_id,
        label=label,
        membership_mode="point_in_time_membership",
        survivorship_controlled=survivorship_controlled,
        delistings_included=not lifecycles.filter(pl.col("status") == "delisted").is_empty(),
        research_policy=RESEARCH_POLICY,
        memberships=memberships,
    )


def _validate_listing_frame(frame: pl.DataFrame, *, expected_status: str) -> None:
    required = {
        "symbol",
        "name",
        "exchange",
        "asset_type",
        "listing_date",
        "delisting_date",
        "status",
        "listing_as_of_date",
        "observed_at",
        "source_hash",
        "source_reference",
    }
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise SecurityLifecycleError(f"{expected_status} listings lack columns: {missing}")
    if frame.is_empty() or set(frame["status"].unique().to_list()) != {expected_status}:
        raise SecurityLifecycleError(f"{expected_status} listing snapshot is empty or inconsistent")
    if frame["listing_date"].null_count():
        raise SecurityLifecycleError(
            f"{expected_status} listings require listing_date for point-in-time use"
        )
    if frame["source_hash"].str.len_chars().ne(64).any():
        raise SecurityLifecycleError(f"{expected_status} listings have invalid source hashes")


def _validate_price_frame(prices: pl.DataFrame) -> None:
    required = {
        "symbol",
        "date",
        "price",
        "raw_close",
        "provider",
        "source_hash",
        "observed_at",
    }
    missing = sorted(required.difference(prices.columns))
    if missing:
        raise SecurityLifecycleError(f"prices lack lifecycle columns: {missing}")
    if prices.filter((pl.col("price") <= 0) | (pl.col("raw_close") <= 0)).height:
        raise SecurityLifecycleError("exit-return prices must be positive")


def _reject_cross_snapshot_conflicts(lifecycles: pl.DataFrame) -> None:
    duplicates = (
        lifecycles.group_by(["symbol", "listing_date"])
        .len()
        .filter(pl.col("len") > 1)
    )
    if not duplicates.is_empty():
        raise SecurityLifecycleError("active/delisted snapshots contain duplicate lifecycles")
    for symbol in lifecycles["symbol"].unique().sort().to_list():
        rows = lifecycles.filter(pl.col("symbol") == symbol).sort("listing_date")
        previous_end: date | None = None
        for index, row in enumerate(rows.iter_rows(named=True)):
            start = row["listing_date"]
            if index > 0 and previous_end is None:
                raise SecurityLifecycleError(f"recycled symbol {symbol} has an open prior interval")
            if previous_end is not None and start <= previous_end:
                raise SecurityLifecycleError(f"recycled symbol {symbol} has overlapping intervals")
            previous_end = row["delisting_date"]


def _check(check_id: str, passed: bool, detail: str) -> dict[str, object]:
    return {"id": check_id, "passed": bool(passed), "blocking": True, "detail": detail}


def _empty_exit_returns() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            "symbol": pl.String,
            "listing_date": pl.Date,
            "delisting_date": pl.Date,
            "last_trade_date": pl.Date,
            "previous_trade_date": pl.Date,
            "exit_raw_close": pl.Float64,
            "exit_adjusted_close": pl.Float64,
            "previous_adjusted_close": pl.Float64,
            "exit_return": pl.Float64,
            "exit_gap_days": pl.Int64,
            "price_provider": pl.String,
            "price_source_hash": pl.String,
            "price_observed_at": pl.Datetime,
            "lifecycle_source_hash": pl.String,
            "status": pl.String,
            "reason": pl.String,
            "liquidation_policy": pl.String,
            "recommendation": pl.String,
        }
    )
