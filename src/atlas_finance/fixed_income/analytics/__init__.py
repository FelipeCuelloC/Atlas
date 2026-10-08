"""Pure bond/curve analytics for Colombian TES and sealed analytics builds."""

ANALYTICS_VERSION = "tes-analytics-1.0"

_LAZY = {
    "Panel": "build",
    "load_panel": "build",
    "build": "build",
    "latest": "build",
}

__all__ = ["ANALYTICS_VERSION", *_LAZY]


def __getattr__(name):
    if name in _LAZY:
        from importlib import import_module

        return getattr(import_module(f"{__name__}.{_LAZY[name]}"), name)
    raise AttributeError(name)
