"""Read the latest sealed analytics build, re-checking the file hashes in its manifest."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.catalog.chain import sha256_bytes


@dataclass(frozen=True)
class Analytics:
    manifest: dict
    snapshot: dict
    timeseries: dict
    snapshot_bytes: bytes
    path: Path

    @property
    def as_of(self) -> str:
        return str(self.manifest["as_of"])

    @property
    def build_id(self) -> str:
        return str(self.manifest["build_id"])


def load_analytics(runtime: Path) -> Analytics | None:
    """Latest sealed build, or ``None`` when there is none. Raises when files do not match."""
    from atlas_finance.fixed_income.analytics.build import latest

    manifest = latest(Path(runtime))
    if manifest is None:
        return None
    folder = Path(runtime) / str(manifest["path"])
    files = manifest.get("files") or {}
    loaded: dict[str, bytes] = {}
    for name in ("snapshot.json", "timeseries.json"):
        try:
            data = (folder / name).read_bytes()
        except OSError as exc:
            raise FixedIncomeError(
                f"Falta {name} del analisis sellado {manifest['build_id']}"
            ) from exc
        if files.get(name) != sha256_bytes(data):
            raise FixedIncomeError(f"{name} no coincide con el manifiesto del analisis sellado")
        loaded[name] = data
    return Analytics(
        manifest=manifest,
        snapshot=json.loads(loaded["snapshot.json"].decode("utf-8")),
        timeseries=json.loads(loaded["timeseries.json"].decode("utf-8")),
        snapshot_bytes=loaded["snapshot.json"],
        path=folder,
    )
