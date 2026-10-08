"""Read-only HTTP projection of the sealed TES artifacts (`/api/tes/...`).

Every function here reads sealed files (or one small store query); nothing is built or written.
`dispatch` returns None when the path is not a TES route so the caller keeps routing.
"""

from __future__ import annotations

import importlib
import json
import math
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from atlas_finance.fixed_income import FixedIncomeError

MONITOR_FILES = {
    "page.html": "text/html; charset=utf-8",
    "card.svg": "image/svg+xml",
    "card.png": "image/png",
}
# The monitor page is self-contained: inline styles and inline SVG, no scripts, no network.
MONITOR_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)
FLAGS = {"recommendation": None, "investment_ready": False, "live_trading": False}
FREQUENCIES = (1, 2, 4)
SCENARIO_SIZES_BP = (25, 50, 100)
CURVE_TENORS = (1.0, 5.0, 10.0)
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class _Bad(ValueError):
    """A request parameter is invalid (HTTP 400)."""


def _today() -> date:
    from atlas_finance.fixed_income.store import BOGOTA

    return datetime.now(UTC).astimezone(BOGOTA).date()


def _lazy(name: str) -> Any:
    """Sibling modules (catalog, publish, forecasts) are imported only when needed."""
    return importlib.import_module(f"atlas_finance.fixed_income.{name}")


def _payload(data: dict[str, Any]) -> dict[str, Any]:
    return {**data, **FLAGS}


def _error(status: int, code: str, message: str) -> tuple[int, dict[str, Any]]:
    return status, {"status": "error", "error": {"code": code, "message": message}, **FLAGS}


# ---- sealed analytics ---------------------------------------------------------------------


def _sealed(runtime: Path) -> tuple[dict[str, Any], Path] | None:
    """(manifest, directory) of the latest analytics build, or None."""
    from atlas_finance.fixed_income.analytics.build import latest

    manifest = latest(runtime)
    if not manifest or not manifest.get("path"):
        return None
    base = (runtime / "fixed-income" / "analytics").resolve()
    directory = (runtime / str(manifest["path"])).resolve()
    if base not in directory.parents or not directory.is_dir():
        return None
    return manifest, directory


def _read_sealed(directory: Path, name: str) -> dict[str, Any] | None:
    try:
        value = json.loads((directory / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _no_analytics() -> tuple[int, dict[str, Any]]:
    return _error(404, "no_analytics", "No hay analítica sellada; ejecute tes-analytics.")


# ---- summary ------------------------------------------------------------------------------


def _store_data_date(runtime: Path) -> str | None:
    from atlas_finance.fixed_income.store import FixedIncomeStore

    store = FixedIncomeStore(runtime)
    if not store.db.exists():
        return None
    with store.connect(readonly=True) as con:
        row = con.execute(
            "SELECT max(o.observed_on) FROM observations o"
            " WHERE starts_with(o.series, 'tes_')"
            " AND EXISTS (SELECT 1 FROM receipts r WHERE r.batch_id = o.batch_id"
            " AND r.status = 'ok')"
        ).fetchone()
    return row[0].isoformat() if row and row[0] is not None else None


def _snapshot_data_date(snapshot: dict[str, Any] | None) -> str | None:
    dates = [
        str(item["last_observed_on"])
        for item in (snapshot or {}).get("inputs", [])
        if str(item.get("series", "")).startswith("tes_") and item.get("last_observed_on")
    ]
    return max(dates) if dates else None


def inbox_pending(runtime: Path) -> int:
    inbox = runtime / "fixed-income" / "inbox"
    try:
        return sum(1 for path in inbox.iterdir() if path.is_file())
    except OSError:
        return 0


def _publication_reviewed() -> bool:
    try:
        return bool(_lazy("publish").publication_gate().get("reviewed"))
    except Exception:  # noqa: BLE001 - a missing or broken gate means "not reviewed"
        return False


def _latest_monitor_summary(runtime: Path) -> dict[str, Any] | None:
    try:
        found = _lazy("publish").latest_monitor(runtime)
    except Exception:  # noqa: BLE001
        return None
    if not found:
        return None
    return {"instance_id": found.get("instance_id"), "as_of": found.get("as_of")}


def summary(runtime: Path) -> dict[str, Any]:
    from atlas_finance.fixed_income.analytics.conventions import load_conventions
    from atlas_finance.fixed_income.bizdays import business_days_between, load_closures

    conventions = load_conventions()
    sealed = _sealed(runtime)
    manifest = sealed[0] if sealed else {}
    snapshot = _read_sealed(sealed[1], "snapshot.json") if sealed else None
    try:
        data_date = _store_data_date(runtime) or _snapshot_data_date(snapshot)
    except (FixedIncomeError, OSError):
        data_date = _snapshot_data_date(snapshot)
    behind = None
    stale = True  # no data at all counts as stale
    if data_date:
        behind = business_days_between(date.fromisoformat(data_date), _today(), load_closures())
        stale = behind > conventions.stale_business_days
    return _payload(
        {
            "as_of": manifest.get("as_of"),
            "data_date": data_date,
            "business_days_behind": behind,
            "stale": stale,
            "build_id": manifest.get("build_id"),
            "conventions_verified": conventions.verified,
            "publication": {"reviewed": _publication_reviewed()},
            "latest_monitor": _latest_monitor_summary(runtime),
            "inbox_pending": inbox_pending(runtime),
        }
    )


# ---- series -------------------------------------------------------------------------------


def _series(runtime: Path, query: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    sealed = _sealed(runtime)
    series_file = _read_sealed(sealed[1], "timeseries.json") if sealed else None
    if sealed is None or series_file is None:
        return _no_analytics()
    available = series_file.get("series", {})
    wanted: list[str] = []
    for chunk in query.get("ids", []):
        wanted += [part.strip() for part in chunk.split(",") if part.strip()]
    wanted = list(dict.fromkeys(wanted))
    unknown = [name for name in wanted if name not in available]
    if unknown:
        return _error(
            400,
            "unknown_series",
            f"Series desconocidas: {', '.join(unknown)}. "
            f"Disponibles: {', '.join(sorted(available))}",
        )
    selected = wanted or list(available)
    return 200, _payload(
        {
            "as_of": sealed[0].get("as_of"),
            "build_id": sealed[0].get("build_id"),
            "dates": series_file.get("dates", []),
            "series": {name: available[name] for name in selected},
        }
    )


# ---- bond calculator ----------------------------------------------------------------------


def _number(query: dict[str, list[str]], name: str) -> float | None:
    values = query.get(name)
    if not values or values[0].strip() == "":
        return None
    try:
        value = float(values[0].replace(",", "."))
    except ValueError as exc:
        raise _Bad(f"{name} debe ser un número") from exc
    if not math.isfinite(value):
        raise _Bad(f"{name} debe ser finito")
    return value


def _bond(runtime: Path, query: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    from atlas_finance.fixed_income.analytics import bonds
    from atlas_finance.fixed_income.analytics.conventions import load_conventions

    conventions = load_conventions()
    try:
        coupon_pct = _number(query, "coupon")
        maturity = _number(query, "maturity_years")
        yield_pct = _number(query, "yield")
        price = _number(query, "price")
        frequency_value = _number(query, "frequency")
        if coupon_pct is None or maturity is None:
            raise _Bad("coupon (en %) y maturity_years son obligatorios")
        if not 0 <= coupon_pct <= 50:
            raise _Bad("coupon debe estar entre 0 y 50 (%)")
        if not 0 < maturity <= 40:
            raise _Bad("maturity_years debe cumplir 0 < plazo <= 40")
        frequency = conventions.coupon_frequency if frequency_value is None else frequency_value
        if frequency != int(frequency) or int(frequency) not in FREQUENCIES:
            raise _Bad("frequency debe ser 1, 2 o 4")
        frequency = int(frequency)
        if (yield_pct is None) == (price is None):
            raise _Bad("indique exactamente uno de yield (en %) o price (limpio, por 100)")
        if yield_pct is not None and not -50 <= yield_pct <= 500:
            raise _Bad("yield debe estar entre -50 y 500 (%)")
        if price is not None and not 0 < price <= 1000:
            raise _Bad("price debe cumplir 0 < precio <= 1000")
        coupon = coupon_pct / 100.0
        try:
            rate = yield_pct / 100.0 if yield_pct is not None else None
            if rate is None:
                rate = bonds.yield_from_price(coupon, maturity, price, frequency)
        except ValueError as exc:
            raise _Bad(f"no se pudo resolver el rendimiento: {exc}") from exc
    except _Bad as exc:
        return _error(400, "invalid_request", str(exc))

    quote = bonds.price_from_yield(coupon, maturity, rate, frequency)
    scenarios = []
    for size in SCENARIO_SIZES_BP:
        for sign, tag, word in ((1, "up", "+"), (-1, "down", "-")):
            shifted = bonds.price_from_yield(
                coupon, maturity, rate + sign * size / 10000.0, frequency
            )
            scenarios.append(
                {
                    "id": f"parallel_{tag}_{size}",
                    "label": f"Paralelo {word}{size} pb",
                    "shock_bp": sign * size,
                    "price_change_pct": (shifted["dirty"] / quote["dirty"] - 1.0) * 100.0,
                }
            )
    from_curve, reason, curve_as_of = _from_curve(runtime, coupon, maturity, frequency, conventions)
    flags = ["yield_effective_annual"]
    if not conventions.verified:
        flags.append("conventions_unverified")
    return 200, _payload(
        {
            "inputs": {
                "coupon": coupon_pct,
                "maturity_years": maturity,
                "yield": rate * 100.0,
                "given": "price" if price is not None else "yield",
                "frequency": frequency,
                "price_basis": "clean per 100 of face",
            },
            "price": quote,
            "yield": rate * 100.0,
            "risk": bonds.risk(coupon, maturity, rate, frequency),
            "from_curve": from_curve,
            "from_curve_reason": reason,
            "from_curve_as_of": curve_as_of,
            "scenarios": scenarios,
            "conventions_verified": conventions.verified,
            "exactness": {
                "price": "exact",
                "yield": "exact",
                "risk": "exact",
                "scenarios": "exact",
                "from_curve": "model",
            },
            "flags": flags,
        }
    )


def _from_curve(runtime, coupon, maturity, frequency, conventions):
    """Price on the latest COP Nelson-Siegel curve, only when no cash flow needs extrapolation."""
    from atlas_finance.fixed_income.analytics import bonds
    from atlas_finance.fixed_income.analytics.curve import interp_zero

    sealed = _sealed(runtime)
    snapshot = _read_sealed(sealed[1], "snapshot.json") if sealed else None
    if snapshot is None:
        return None, "Sin analítica sellada: no hay curva disponible.", None
    nodes = (snapshot.get("nodes") or {}).get("cop") or {}
    try:
        zeros = [float(nodes[str(int(t))]) / 100.0 for t in CURVE_TENORS]
    except (KeyError, TypeError, ValueError):
        return None, "La analítica sellada no trae los nodos 1a, 5a y 10a COP.", None
    flows = bonds.cashflows(coupon, maturity, frequency)
    lowest, highest = CURVE_TENORS[0], CURVE_TENORS[-1]
    if flows[0][0] < lowest - 1e-9 or flows[-1][0] > highest + 1e-9:
        return (
            None,
            f"Hay flujos fuera del rango de la curva ({lowest:g}a a {highest:g}a); "
            "no se extrapola.",
            None,
        )
    tau = float((snapshot.get("curve") or {}).get("tau") or conventions.ns_tau_years)
    compounding = (snapshot.get("conventions") or {}).get(
        "zero_compounding", conventions.zero_compounding
    )

    def zero_fn(years: float) -> float:
        return interp_zero(years, CURVE_TENORS, zeros, method="ns", tau=tau)

    try:
        quote = bonds.price_from_curve(
            coupon, maturity, zero_fn, frequency, compounding=compounding
        )
    except ValueError as exc:
        return None, f"No se pudo valorar con la curva: {exc}", None
    try:
        implied: float | None = (
            bonds.yield_from_price(coupon, maturity, quote["clean"], frequency) * 100.0
        )
    except ValueError:
        implied = None
    return {"price": quote, "yield": implied}, None, snapshot.get("as_of")


# ---- catalog, forecasts -------------------------------------------------------------------


def _module_error(exc: Exception) -> tuple[int, dict[str, Any]]:
    if isinstance(exc, ImportError):
        return _error(503, "module_unavailable", "Este producto aún no está disponible.")
    return _error(503, "tes_error", str(exc))


def _catalog(runtime: Path) -> tuple[int, dict[str, Any]]:
    try:
        products = _lazy("catalog").list_instances(runtime)
    except (ImportError, FixedIncomeError, OSError, ValueError) as exc:
        return _module_error(exc)
    return 200, _payload({"products": products})


def _instance(runtime: Path, product: str, instance: str) -> tuple[int, dict[str, Any]]:
    if not _SAFE_NAME.match(product) or not _SAFE_NAME.match(instance):
        return _error(400, "invalid_request", "Identificador de producto o instancia inválido.")
    try:
        envelope = _lazy("catalog").read_instance(runtime, product, instance)
    except ImportError as exc:
        return _module_error(exc)
    except (FixedIncomeError, OSError, KeyError, ValueError) as exc:
        return _error(404, "not_found", f"Instancia no encontrada: {exc}")
    return 200, _payload(dict(envelope))


def _forecasts(runtime: Path) -> tuple[int, dict[str, Any]]:
    try:
        payload = _lazy("forecasts").forecasts_payload(runtime)
    except (ImportError, FixedIncomeError, OSError, ValueError) as exc:
        return _module_error(exc)
    return 200, _payload(dict(payload))


# ---- monitor files ------------------------------------------------------------------------


@dataclass(frozen=True)
class MonitorFile:
    body: bytes
    content_type: str
    csp: str = MONITOR_CSP


def is_monitor_file_route(segments: list[str]) -> bool:
    return segments[:4] == ["api", "tes", "monitor", "latest"] and len(segments) == 5


def monitor_file(runtime: Path, name: str) -> MonitorFile | None:
    """Bytes of the latest sealed monitor file; only the three known names, only inside the
    runtime's fixed-income folder."""
    content_type = MONITOR_FILES.get(name)
    if content_type is None:
        return None
    try:
        found = _lazy("publish").latest_monitor(runtime)
        if not found or not found.get("dir"):
            return None
        directory = Path(found["dir"])
        if not directory.is_absolute():
            directory = runtime / directory
        directory = directory.resolve()
        base = (runtime / "fixed-income").resolve()
        target = (directory / name).resolve()
        if base not in directory.parents or target.parent != directory or not target.is_file():
            return None
        return MonitorFile(target.read_bytes(), content_type)
    except Exception:  # noqa: BLE001 - absent, unreadable or unavailable all read as "not there"
        return None


# ---- entry point --------------------------------------------------------------------------


def dispatch(
    runtime_root: Path, segments: list[str], query: dict[str, list[str]] | None = None
) -> tuple[int, dict[str, Any]] | None:
    if segments[:2] != ["api", "tes"]:
        return None
    query = query or {}
    rest = segments[2:]
    try:
        if rest == ["summary"]:
            return 200, summary(runtime_root)
        if rest == ["analytics", "latest"]:
            sealed = _sealed(runtime_root)
            snapshot = _read_sealed(sealed[1], "snapshot.json") if sealed else None
            if snapshot is None:
                return _no_analytics()
            return 200, _payload(snapshot)
        if rest == ["series"]:
            return _series(runtime_root, query)
        if rest == ["bond"]:
            return _bond(runtime_root, query)
        if rest == ["catalog"]:
            return _catalog(runtime_root)
        if len(rest) == 3 and rest[0] == "catalog":
            return _instance(runtime_root, rest[1], rest[2])
        if rest == ["forecasts"]:
            return _forecasts(runtime_root)
    except (FixedIncomeError, OSError) as exc:
        return _error(503, "tes_error", str(exc))
    return _error(404, "not_found", f"unknown endpoint: /{'/'.join(segments)}")


CONTRACT_ENDPOINTS = [
    "GET /api/fixed-income/status",
    "GET /api/project-focus",
    "GET /api/library",
    "GET /api/library/methods",
    "GET /api/library/papers/{paper_id}",
    "GET /api/library/papers/{paper_id}/pdf/{sha256}",
    "POST /api/library/papers/{paper_id}/pdf",
    "GET /api/tes/summary",
    "GET /api/tes/analytics/latest",
    "GET /api/tes/series",
    "GET /api/tes/bond",
    "GET /api/tes/catalog",
    "GET /api/tes/catalog/{product}/{instance}",
    "GET /api/tes/forecasts",
    "GET /api/tes/monitor/latest/{page.html|card.svg|card.png}",
]
