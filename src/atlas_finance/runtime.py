from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ATLAS_HOME_ENV = "ATLAS_HOME"
ATLAS_CONFIG_ENV = "ATLAS_CONFIG"
HOME_POINTER_NAME = "atlas-home.json"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def repository_root() -> Path:
    return Path(__file__).resolve().parents[2]


def resource_root() -> Path:
    """Folder holding bundled read-only resources: the checkout, or the frozen bundle."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)).resolve()
    return repository_root()


def home_pointer_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / "Atlas" / HOME_POINTER_NAME


def read_home_pointer() -> dict[str, str]:
    """Where the desktop build finds the existing installation; never created implicitly."""
    path = home_pointer_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {str(key): str(value) for key, value in payload.items() if isinstance(value, str)}


def default_runtime_root() -> Path:
    """Return the ignored runtime folder inside the self-contained Atlas directory."""
    configured = os.environ.get(ATLAS_HOME_ENV)
    if configured:
        return Path(configured).expanduser().resolve()
    if is_frozen():
        # A frozen build must reuse the existing ledgers, never start a parallel runtime.
        pointed = read_home_pointer().get("runtime_root")
        if not pointed:
            raise RuntimeError(
                f"Atlas desktop has no runtime configured; run scripts/install-desktop.ps1 "
                f"to write {home_pointer_path()}"
            )
        return Path(pointed).expanduser().resolve()

    return (repository_root() / ".atlas-runtime").resolve()


def resolve_runtime_root(value: str | None) -> Path:
    return Path(value).expanduser().resolve() if value else default_runtime_root()


def config_root() -> Path:
    configured = os.environ.get(ATLAS_CONFIG_ENV)
    if configured:
        return Path(configured).expanduser().resolve()
    if is_frozen():
        pointed = read_home_pointer().get("config_root")
        if pointed:
            return Path(pointed).expanduser().resolve()
    return resource_root() / "config"


def source_root() -> Path | None:
    """Checkout whose .venv runs jobs; the frozen shell learns it from the pointer."""
    if is_frozen():
        pointed = read_home_pointer().get("source_root")
        return Path(pointed).expanduser().resolve() if pointed else None
    return repository_root()


def frontend_dist() -> Path:
    if is_frozen():
        return resource_root() / "frontend_dist"
    return repository_root() / "frontend" / "dist"
