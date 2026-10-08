"""Canonical JSON, hashing and a small hash-chained JSONL ledger (same pattern as lab.ledger)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atlas_finance.ledger_io import append_chained_records


class CatalogLedgerError(RuntimeError):
    """The catalogue ledger is damaged or changed underneath a writer."""


class ForecastLedgerError(RuntimeError):
    """The forecasts ledger is damaged or changed underneath a writer."""


def canonical(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_of(value: Any) -> str:
    return sha256_text(canonical(value))


def record_hash(record: dict[str, Any]) -> str:
    return hash_of({k: v for k, v in record.items() if k != "record_hash"})


def make_reader(label: str, error: type[RuntimeError]) -> Callable[[Path], list[dict[str, Any]]]:
    def read(path: Path) -> list[dict[str, Any]]:
        if not path.is_file():
            return []
        records: list[dict[str, Any]] = []
        previous: str | None = None
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise error(f"{label}: JSON invalido en la linea {number}") from exc
            if not isinstance(record, dict) or record.get("sequence") != number:
                raise error(f"{label}: la secuencia no es contigua en la linea {number}")
            if record.get("previous_record_hash") != previous:
                raise error(f"{label}: el encadenamiento falla en la linea {number}")
            if record.get("record_hash") != record_hash(record):
                raise error(f"{label}: el hash del registro {number} no coincide")
            if (
                record.get("recommendation") is not None
                or record.get("live_trading") is not False
                or record.get("investment_ready") is not False
            ):
                raise error(f"{label}: el registro {number} viola las invariantes de solo analisis")
            previous = str(record["record_hash"])
            records.append(record)
        return records

    return read


def append_record(
    path: Path,
    body: dict[str, Any],
    *,
    reader: Callable[[Path], list[dict[str, Any]]],
    error: type[RuntimeError],
    policy: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    previous = reader(path)
    record: dict[str, Any] = {
        **body,
        "sequence": len(previous) + 1,
        "policy": policy,
        "recorded_at": (now or datetime.now(UTC)).isoformat(),
        "previous_record_hash": previous[-1]["record_hash"] if previous else None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    record["record_hash"] = record_hash(record)
    append_chained_records(
        path,
        previous=previous,
        appended=[record],
        reader=reader,
        hash_key="record_hash",
        error_type=error,
    )
    return record


read_catalog_ledger = make_reader("catalogo", CatalogLedgerError)
read_forecast_ledger = make_reader("pronosticos", ForecastLedgerError)


def catalog_ledger_path(runtime: Path) -> Path:
    return Path(runtime) / "fixed-income" / "ledgers" / "catalog.jsonl"


def forecast_ledger_path(runtime: Path) -> Path:
    return Path(runtime) / "fixed-income" / "ledgers" / "forecasts.jsonl"
