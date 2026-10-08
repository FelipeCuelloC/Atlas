"""Explicit project freeze; dates are review targets, never automatic unlocks."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from atlas_finance.runtime import config_root

DISCLAIMER = "Análisis educativo, no asesoría de inversión."
FROZEN_COMMANDS = frozenset(
    {
        "company",
        "financials",
        "research",
        "daily",
        "world-run",
        "world-agents",
        "lab-run",
        "lifecycle-run",
        "thesis-add",
        "research-drafts",
        "research-ops",
        "quant-run",
        "phase4-run",
        "reference-run",
        "shadow-portfolio",
        "work-queue",
        "research-draft-preflight",
        "draft-review",
    }
)
FROZEN_JOBS = frozenset({"prices", "cycle", "world", "ops", "phase4"})


def tes_progress(runtime_root: Path | None) -> tuple[str, str]:
    """(monitor_status, postmaker_status) from file presence only; cheap, never writes.

    Without a runtime nothing can be known, so the original pending values are kept."""
    if runtime_root is None:
        return "pending_official_sources", "pending_monitor"
    base = runtime_root / "fixed-income"
    try:
        has_monitor = next(base.glob("catalog/monitor-semanal/*/*/artifact.json"), None) is not None
        if has_monitor:
            monitor = "monitor_ready"
        elif (base / "analytics" / "latest.json").is_file():
            monitor = "analytics_ready"
        elif (base / "fixed_income.duckdb").is_file():
            monitor = "data_loaded"
        else:
            monitor = "pending_official_sources"
        if (base / "export" / "colpulse" / "manifest.json").is_file():
            return monitor, "export_ready"
    except OSError:
        return "pending_official_sources", "pending_monitor"
    return monitor, "pending_export" if has_monitor else "pending_monitor"


class FocusError(ValueError):
    """Invalid policy or an action blocked by the approved freeze."""


@dataclass(frozen=True)
class Focus:
    freeze_legacy: bool
    started_on: str
    review_on: str

    def payload(self, runtime_root: Path | None = None) -> dict[str, object]:
        monitor_status, postmaker_status = tes_progress(runtime_root)
        return {
            "focus": "colombian_fixed_income",
            "freeze_legacy": self.freeze_legacy,
            "started_on": self.started_on,
            "review_on": self.review_on,
            "automatic_unfreeze": False,
            "disclaimer": DISCLAIMER,
            "monitor_status": monitor_status,
            "postmaker_status": postmaker_status,
            "recommendation": None,
            "investment_ready": False,
            "live_trading": False,
        }


def load_focus(path: Path | None = None) -> Focus:
    path = path if path is not None else config_root() / "project_focus.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise ValueError("schema_version debe ser 1")
        if type(payload.get("freeze_legacy")) is not bool:
            raise ValueError("freeze_legacy debe ser booleano")
        start = date.fromisoformat(payload["started_on"])
        review = date.fromisoformat(payload["review_on"])
        if (review - start).days != 56:
            raise ValueError("review_on debe estar a ocho semanas de started_on")
        return Focus(payload["freeze_legacy"], start.isoformat(), review.isoformat())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FocusError(f"Configuración de foco inválida: revise {path}: {exc}") from exc


def ensure_command_allowed(command: str, focus: Focus | None = None) -> None:
    focus = load_focus() if focus is None else focus
    if focus.freeze_legacy and command in FROZEN_COMMANDS:
        raise FocusError(
            f"Módulo congelado: {command}. Atlas prioriza el monitor TES; "
            f"revisión {focus.review_on}."
        )
