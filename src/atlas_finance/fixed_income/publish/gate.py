# ruff: noqa: E501
"""Publication gate: nothing is public until a person records the Banrep reuse review."""

from __future__ import annotations

import json
from pathlib import Path

from atlas_finance.runtime import config_root


def publication_gate(path: Path | None = None) -> dict:
    """``{"reviewed": bool, "reviewed_on": str|None, "note": str}``; unreadable means not reviewed."""
    target = Path(path) if path else config_root() / "tes_publication.json"
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if raw["schema_version"] != 1:
            raise ValueError("schema_version no compatible")
        reviewed_on = raw.get("reviewed_on")
        reviewed = bool(raw["banrep_reuse_reviewed"]) and bool(reviewed_on)
        note = str(raw.get("note") or "")
        if raw["banrep_reuse_reviewed"] and not reviewed_on:
            note = (note + " | revision marcada sin fecha: se trata como no revisada").strip(" |")
        return {
            "reviewed": reviewed,
            "reviewed_on": str(reviewed_on) if reviewed else None,
            "note": note,
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {
            "reviewed": False,
            "reviewed_on": None,
            "note": f"Configuracion de publicacion ausente o invalida ({type(exc).__name__}); se trata como no revisada",
        }
