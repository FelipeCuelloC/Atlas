"""Hash-chained record of every experiment the lab attempts.

The intent is written before a trial runs and the result after it, so a failed or abandoned
attempt still counts toward the number of things tried. That count deflates every Sharpe.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atlas_finance.ledger_io import append_chained_records

LEDGER_NAME = "lab_trials.jsonl"
POLICY = "research_lab_trials_no_selection_no_orders_v1"


class LabLedgerError(RuntimeError):
    """The trial ledger is damaged or changed underneath a writer."""


def ledger_path(runtime_root: Path) -> Path:
    return runtime_root / "state" / LEDGER_NAME


def _record_hash(record: dict[str, object]) -> str:
    payload = {key: value for key, value in record.items() if key != "record_hash"}
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def read_ledger(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    previous: str | None = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LabLedgerError(f"invalid JSON in lab ledger at line {number}") from exc
        if not isinstance(record, dict) or record.get("sequence") != number:
            raise LabLedgerError("lab ledger sequence is not contiguous")
        if record.get("previous_record_hash") != previous:
            raise LabLedgerError("lab ledger chain link is invalid")
        if record.get("record_hash") != _record_hash(record):
            raise LabLedgerError("lab ledger record hash is invalid")
        if record.get("recommendation") is not None or record.get("live_trading") is not False:
            raise LabLedgerError("lab ledger violates research-only invariants")
        previous = str(record["record_hash"])
        records.append(record)
    return records


def append(
    runtime_root: Path, body: dict[str, Any], *, now: datetime | None = None
) -> dict[str, Any]:
    path = ledger_path(runtime_root)
    previous = read_ledger(path)
    record: dict[str, Any] = {
        **body,
        "sequence": len(previous) + 1,
        "policy": POLICY,
        "recorded_at": (now or datetime.now(UTC)).isoformat(),
        "previous_record_hash": previous[-1]["record_hash"] if previous else None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    record["record_hash"] = _record_hash(record)
    append_chained_records(
        path,
        previous=previous,
        appended=[record],
        reader=read_ledger,
        hash_key="record_hash",
        error_type=LabLedgerError,
    )
    return record


def results(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [record for record in records if record.get("phase") == "result"]


def distinct_specs(records: list[dict[str, Any]], *, family: str | None = None) -> int:
    """Number of different things ever tried, finished or not."""
    return len(
        {
            record["spec_hash"]
            for record in records
            if family is None or record.get("family") == family
        }
    )
