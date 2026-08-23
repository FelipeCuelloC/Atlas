from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from atlas_finance.connectors.market_data import MarketDataError
from atlas_finance.connectors.tiingo import TiingoClient
from atlas_finance.connectors.tiingo_directory import (
    TiingoDirectoryClient,
    TiingoMetadataClient,
    build_historical_cohort,
    verified_cohort_to_listing_frames,
)
from atlas_finance.quant.security_lifecycle import (
    SecurityLifecycleError,
    build_security_lifecycle_package,
)
from atlas_finance.storage import Warehouse


class LifecycleRunError(RuntimeError):
    """Raised when the historical universe cannot be proven or materialized."""


@dataclass(frozen=True)
class LifecycleRunConfig:
    schema_version: int
    universe_id: str
    label: str
    formation_date: date
    sample_size: int
    sample_seed: str
    exchanges: tuple[str, ...]
    expected_directory_sha256: str
    expected_symbols: tuple[str, ...]
    maximum_exit_gap_days: int
    sectors: tuple[tuple[str, str], ...]

    @property
    def sector_by_symbol(self) -> dict[str, str]:
        return dict(self.sectors)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "universe_id": self.universe_id,
            "label": self.label,
            "formation_date": self.formation_date.isoformat(),
            "sample_size": self.sample_size,
            "sample_seed": self.sample_seed,
            "exchanges": list(self.exchanges),
            "expected_directory_sha256": self.expected_directory_sha256,
            "expected_symbols": list(self.expected_symbols),
            "maximum_exit_gap_days": self.maximum_exit_gap_days,
            "sectors": self.sector_by_symbol,
        }


@dataclass(frozen=True)
class LifecycleRunOutcome:
    run_id: str
    artifact_dir: Path
    universe_path: Path
    exit_returns_path: Path
    optimization_path: Path
    summary: dict[str, object]


def load_lifecycle_run_config(path: Path) -> LifecycleRunConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        config = LifecycleRunConfig(
            schema_version=int(payload["schema_version"]),
            universe_id=str(payload["universe_id"]),
            label=str(payload["label"]),
            formation_date=date.fromisoformat(str(payload["formation_date"])),
            sample_size=int(payload["sample_size"]),
            sample_seed=str(payload["sample_seed"]),
            exchanges=tuple(sorted(str(value).upper() for value in payload["exchanges"])),
            expected_directory_sha256=str(payload["expected_directory_sha256"]),
            expected_symbols=tuple(str(value).upper() for value in payload["expected_symbols"]),
            maximum_exit_gap_days=int(payload["maximum_exit_gap_days"]),
            sectors=tuple(
                sorted(
                    (str(symbol).upper(), str(sector))
                    for symbol, sector in payload["sectors"].items()
                )
            ),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise LifecycleRunError(f"invalid lifecycle run config {path}: {exc}") from exc
    _validate_config(config)
    return config


def run_lifecycle_ingestion(
    runtime_root: Path,
    *,
    config_path: Path,
    tiingo_api_key: str | None,
    optimization_template_path: Path,
    refresh_directory: bool = False,
    refresh_verifications: bool = False,
    refresh_prices: bool = False,
    offline: bool = False,
) -> LifecycleRunOutcome:
    runtime_root = runtime_root.resolve()
    config = load_lifecycle_run_config(config_path)
    try:
        directory = TiingoDirectoryClient(runtime_root).fetch(
            refresh=refresh_directory, offline=offline
        )
        if directory.snapshot.sha256 != config.expected_directory_sha256:
            raise LifecycleRunError(
                "Tiingo directory hash changed; review the new cohort before changing the pin"
            )
        cohort = build_historical_cohort(
            directory,
            formation_date=config.formation_date,
            sample_size=config.sample_size,
            seed=config.sample_seed,
            exchanges=set(config.exchanges),
        )
        symbols = tuple(str(value) for value in cohort["symbol"].to_list())
        if symbols != config.expected_symbols:
            raise LifecycleRunError(
                f"pinned cohort mismatch: expected {config.expected_symbols}, got {symbols}"
            )

        metadata_client = TiingoMetadataClient(runtime_root, api_key=tiingo_api_key)
        verifications: list[dict[str, object]] = []
        for symbol in symbols:
            verification, _snapshot = metadata_client.fetch_exact(
                symbol,
                feed_as_of=directory.feed_as_of,
                refresh=refresh_verifications,
                offline=offline,
            )
            verifications.append(verification)
        active, delisted = verified_cohort_to_listing_frames(cohort, verifications)
        if active.is_empty() or delisted.is_empty():
            raise LifecycleRunError("historical cohort must contain active and delisted securities")

        warehouse_path = runtime_root / "data" / "atlas.duckdb"
        warehouse = Warehouse(warehouse_path)
        warehouse.initialize()
        price_client = TiingoClient(
            runtime_root,
            api_key=tiingo_api_key,
            start_date=date(2000, 1, 1),
        )
        for symbol in symbols:
            bundle = price_client.fetch_daily(
                symbol,
                refresh=refresh_prices,
                offline=offline,
            )
            warehouse.write_market_prices_eod(bundle.prices)
        prices = _load_prices(
            warehouse,
            symbols=symbols,
            as_of=directory.feed_as_of,
        )
        package = build_security_lifecycle_package(
            active,
            delisted,
            prices,
            universe_id=config.universe_id,
            label=config.label,
            analysis_start=config.formation_date,
            analysis_end=directory.feed_as_of,
            symbols=set(symbols),
            maximum_exit_gap_days=config.maximum_exit_gap_days,
        )
        if not package.audit.passed:
            raise LifecycleRunError(
                "historical lifecycle audit failed: "
                f"missing exits={list(package.audit.missing_exit_symbols)}"
            )
    except (MarketDataError, SecurityLifecycleError, ValueError) as exc:
        raise LifecycleRunError(str(exc)) from exc

    started = datetime.now(UTC)
    fingerprint = _frames_sha256(cohort, active, delisted, prices, package.exit_returns)
    run_id = f"lifecycle-{started.strftime('%Y%m%dT%H%M%S%fZ')}-{fingerprint[:8]}"
    output_dir = runtime_root / "artifacts" / "lifecycle" / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    cohort.write_csv(output_dir / "cohort.csv")
    pl.DataFrame(verifications, strict=False, infer_schema_length=None).write_csv(
        output_dir / "status_verifications.csv"
    )
    package.lifecycles.write_csv(output_dir / "security_lifecycles.csv")
    package.exit_returns.write_csv(output_dir / "quant_exit_returns.csv")
    universe_path = output_dir / "quant_universe.json"
    _write_json(universe_path, package.universe.to_dict())
    _write_json(output_dir / "audit.json", package.audit.to_dict())
    optimization_path = output_dir / "quant_optimization.json"
    optimization_payload = json.loads(optimization_template_path.read_text(encoding="utf-8"))
    optimization_payload["sectors"] = config.sector_by_symbol
    _write_json(optimization_path, optimization_payload)
    summary: dict[str, object] = {
        **package.summary(),
        "run_id": run_id,
        "formation_date": config.formation_date.isoformat(),
        "feed_as_of": directory.feed_as_of.isoformat(),
        "cohort_seed": config.sample_seed,
        "cohort_size": len(symbols),
        "symbols": list(symbols),
        "active_symbols": active.height,
        "delisted_symbols": delisted.height,
        "verified_exit_returns": package.audit.exit_rows,
        "directory_sha256": directory.snapshot.sha256,
        "selection_rule": (
            "smallest SHA-256(seed|ticker|coverage_start) among US common stocks "
            "covered on formation_date"
        ),
        "lifecycle_identity_source": "tiingo_exact_eod_metadata",
        "historical_index_membership_claim": None,
        "automatic_selection": None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(output_dir / "summary.json", summary)
    artifacts = sorted(path for path in output_dir.iterdir() if path.is_file())
    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "generated_at": started.isoformat(),
        "config": config.to_dict(),
        "directory_url": directory.snapshot.url,
        "directory_sha256": directory.snapshot.sha256,
        "core_fingerprint": fingerprint,
        "artifact_sha256": {
            path.name: _file_sha256(path) for path in artifacts if path.name != "manifest.json"
        },
        "api_tokens_persisted": False,
        "broker_connected": False,
        "orders_created": 0,
        "live_trading": False,
    }
    _write_json(output_dir / "manifest.json", manifest)
    return LifecycleRunOutcome(
        run_id,
        output_dir,
        universe_path,
        output_dir / "quant_exit_returns.csv",
        optimization_path,
        summary,
    )


def _load_prices(
    warehouse: Warehouse, *, symbols: tuple[str, ...], as_of: date
) -> pl.DataFrame:
    frames: list[pl.DataFrame] = []
    for symbol in symbols:
        frame = warehouse.load_market_prices(symbol, as_of=as_of.isoformat())
        if frame.is_empty():
            raise LifecycleRunError(f"no verified prices were stored for {symbol}")
        frames.append(frame)
    return (
        pl.concat(frames, how="vertical_relaxed")
        .select(
            pl.col("symbol").cast(pl.String),
            pl.col("date").cast(pl.Date),
            pl.col("adjusted_close").cast(pl.Float64).alias("price"),
            pl.col("close").cast(pl.Float64).alias("raw_close"),
            pl.col("provider").cast(pl.String),
            pl.col("source_hash").cast(pl.String),
            pl.col("observed_at").cast(pl.Datetime),
        )
        .sort(["symbol", "date"])
    )


def _validate_config(config: LifecycleRunConfig) -> None:
    if config.schema_version != 1:
        raise LifecycleRunError("only lifecycle run schema_version 1 is supported")
    if config.sample_size != len(config.expected_symbols) or config.sample_size < 2:
        raise LifecycleRunError("sample size must match expected_symbols")
    if len(config.expected_directory_sha256) != 64:
        raise LifecycleRunError("expected_directory_sha256 must be a SHA-256")
    if set(config.sector_by_symbol) != set(config.expected_symbols):
        raise LifecycleRunError("sector mapping must exactly match expected_symbols")
    if not config.exchanges or config.maximum_exit_gap_days < 0:
        raise LifecycleRunError("lifecycle exchange or exit assumptions are invalid")


def _frames_sha256(*frames: pl.DataFrame) -> str:
    digest = hashlib.sha256()
    for frame in frames:
        digest.update(frame.write_csv().encode())
    return digest.hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
