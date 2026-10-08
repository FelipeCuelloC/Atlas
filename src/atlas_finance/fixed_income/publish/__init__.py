"""Publication: gate, SVG primitives, weekly monitor and the ColPulse export package.

Public names are imported lazily so that ``publication_gate`` stays cheap to import.
"""

from __future__ import annotations

from importlib import import_module

_LAZY = {
    "publication_gate": "gate",
    "build_monitor": "monitor",
    "latest_monitor": "monitor",
    "export_colpulse": "export",
}

__all__ = list(_LAZY)


def __getattr__(name):
    if name in _LAZY:
        return getattr(import_module(f"{__name__}.{_LAZY[name]}"), name)
    raise AttributeError(name)
