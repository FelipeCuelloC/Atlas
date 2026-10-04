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


class FocusError(ValueError):
    """Invalid policy or an action blocked by the approved freeze."""


@dataclass(frozen=True)
class Focus:
    freeze_legacy: bool
    started_on: str
    review_on: str

    def payload(self) -> dict[str, object]:
        return {
            "focus": "colombian_fixed_income",
            "freeze_legacy": self.freeze_legacy,
            "started_on": self.started_on,
            "review_on": self.review_on,
            "automatic_unfreeze": False,
            "disclaimer": DISCLAIMER,
            "monitor_status": "pending_official_sources",
            "postmaker_status": "pending_monitor",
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
