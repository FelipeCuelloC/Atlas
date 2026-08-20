from __future__ import annotations

import os
from pathlib import Path

ATLAS_HOME_ENV = "ATLAS_HOME"


def repository_root() -> Path:
    return Path(__file__).resolve().parents[2]


def default_runtime_root() -> Path:
    """Return the ignored runtime folder inside the self-contained Atlas directory."""
    configured = os.environ.get(ATLAS_HOME_ENV)
    if configured:
        return Path(configured).expanduser().resolve()

    return (repository_root() / ".atlas-runtime").resolve()


def resolve_runtime_root(value: str | None) -> Path:
    return Path(value).expanduser().resolve() if value else default_runtime_root()
