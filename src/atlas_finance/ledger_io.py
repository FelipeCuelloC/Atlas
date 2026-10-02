"""Append chained evidence without replacing existing bytes."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path


def append_chained_records(
    path: Path,
    *,
    previous: list[dict[str, object]],
    appended: list[dict[str, object]],
    reader: Callable[[Path], list[dict[str, object]]],
    hash_key: str,
    error_type: type[RuntimeError],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(path.suffix + ".append.lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise error_type(
            "ledger append lock exists; inspect active writers or interrupted append"
        ) from exc
    os.close(descriptor)
    try:
        current = reader(path)
        tip = current[-1][hash_key] if current else None
        expected = previous[-1][hash_key] if previous else None
        if tip != expected:
            raise error_type("ledger changed concurrently; append aborted")
        body = "".join(
            json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
            for row in appended
        ).encode("utf-8")
        if body and path.is_file() and path.stat().st_size:
            with path.open("rb") as existing:
                existing.seek(-1, os.SEEK_END)
                if existing.read(1) != b"\n":
                    body = b"\n" + body
        with path.open("ab") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        verified = reader(path)
        if len(verified) != len(current) + len(appended) or (
            appended and verified[-1][hash_key] != appended[-1][hash_key]
        ):
            raise error_type(
                "ledger verification failed after append; preserve evidence for review"
            )
    finally:
        lock.unlink()
