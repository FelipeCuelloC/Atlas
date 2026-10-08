"""`tes-*` commands. Each prints one JSON object; exit 0 on success, 2 on error.

The catalog, publish and forecasts modules are imported only when a command needs them.
"""

from __future__ import annotations

import argparse
import importlib
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

COMMANDS = (
    "tes-update",
    "tes-analytics",
    "tes-catalog-build",
    "tes-monitor",
    "tes-export",
    "tes-verify",
    "tes-forecast-add",
    "tes-forecast-resolve",
)


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("se esperaba una fecha ISO como 2026-12-31") from exc


def register(subparsers: Any) -> None:
    subparsers.add_parser(
        "tes-update", help="importar la bandeja y consultar fuentes TES (tolera fuentes caídas)"
    )
    analytics = subparsers.add_parser("tes-analytics", help="sellar la analítica TES")
    analytics.add_argument("--as-of", type=_iso_date, help="fecha de corte ISO")
    subparsers.add_parser("tes-catalog-build", help="construir el catálogo de productos TES")
    monitor = subparsers.add_parser("tes-monitor", help="sellar el monitor semanal TES")
    monitor.add_argument(
        "--allow-stale", action="store_true", help="permitir datos desactualizados"
    )
    export = subparsers.add_parser("tes-export", help="escribir el paquete para ColPulse")
    export.add_argument("--public", action="store_true", help="exigir revisión registrada")
    export.add_argument("--out", type=Path, help="carpeta de salida")
    subparsers.add_parser("tes-verify", help="verificar catálogo y almacén TES completos")
    add = subparsers.add_parser("tes-forecast-add", help="emitir un pronóstico (solo humano)")
    add.add_argument("--question", required=True)
    add.add_argument("--outcomes", required=True, help="resultados separados por coma")
    add.add_argument("--probabilities", required=True, help="probabilidades separadas por coma")
    add.add_argument("--resolves-on", required=True, type=_iso_date)
    add.add_argument("--rule-json", required=True, help="regla de resolución como objeto JSON")
    subparsers.add_parser("tes-forecast-resolve", help="resolver pronósticos vencidos")


def _lazy(name: str) -> Any:
    return importlib.import_module(f"atlas_finance.fixed_income.{name}")


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _update(runtime: Path, _args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    """Tolerant by design: a down source is reported, not fatal. Only an empty store fails."""
    from atlas_finance.fixed_income import ingest
    from atlas_finance.fixed_income.store import FixedIncomeStore

    errors: list[Any] = []
    degraded: list[Any] = []
    inbox: dict[str, Any] = {}
    update: dict[str, Any] = {}
    try:
        inbox = ingest.import_inbox(runtime)
        errors += inbox.get("errors", [])
    except Exception as exc:  # noqa: BLE001 - one broken step must not stop the next
        errors.append({"source_id": "inbox", "error": f"{type(exc).__name__}: {exc}"})
    try:
        update = ingest.update(runtime)
        errors += update.get("errors", [])
        degraded += update.get("degraded", [])
    except Exception as exc:  # noqa: BLE001 - network or parser failures are not fatal
        errors.append({"source_id": "update", "error": f"{type(exc).__name__}: {exc}"})
        degraded.append({"source_id": "update", "reason": "error", "detail": str(exc)[:300]})
    store = FixedIncomeStore(runtime)
    try:
        empty = not store.observations() and not store.events()
    except Exception:  # noqa: BLE001
        empty = True
    result = {
        "status": "error" if empty else "partial" if errors else "ok",
        "inbox": inbox,
        "update": update,
        "degraded": degraded,
        "errors": errors,
        "store_empty": empty,
    }
    if empty:
        result["error"] = "No se pudo leer ninguna fuente y el almacén TES está vacío."
        return 2, result
    return 0, result


def _analytics(runtime: Path, args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    from atlas_finance.fixed_income.analytics import build

    return 0, {"status": "ok", "result": build.build(runtime, as_of=args.as_of)}


def _catalog_build(runtime: Path, _args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    return 0, {"status": "ok", "result": _lazy("catalog").build_catalog(runtime)}


def _monitor(runtime: Path, args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    result = _lazy("publish").build_monitor(runtime, allow_stale=args.allow_stale)
    return 0, {"status": "ok", "result": result}


def _export(runtime: Path, args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    result = _lazy("publish").export_colpulse(runtime, args.out, public=args.public)
    return 0, {"status": "ok", "result": result}


def _verify(runtime: Path, _args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    from atlas_finance.fixed_income import FixedIncomeError
    from atlas_finance.fixed_income.store import FixedIncomeStore

    errors: list[str] = []
    catalog: dict[str, Any] = {}
    store: dict[str, Any] = {}
    try:
        catalog = _lazy("catalog").verify_catalog(runtime)
        errors += [str(item) for item in catalog.get("errors", [])]
        if not catalog.get("ok", False) and not catalog.get("errors"):
            errors.append("catálogo: verificación fallida")
    except (FixedIncomeError, OSError, ImportError) as exc:
        errors.append(f"catálogo: {exc}")
    try:
        store = FixedIncomeStore(runtime).verify()
    except (FixedIncomeError, OSError) as exc:
        errors.append(f"almacén: {exc}")
    result = {
        "status": "failed" if errors else "ok",
        "catalog": catalog,
        "store": store,
        "errors": errors,
    }
    return (2 if errors else 0), result


def _forecast_add(runtime: Path, args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    try:
        outcomes = [item.strip() for item in args.outcomes.split(",") if item.strip()]
        probabilities = [float(item) for item in args.probabilities.split(",") if item.strip()]
        rule = json.loads(args.rule_json)
    except ValueError as exc:
        raise ValueError(f"argumentos inválidos: {exc}") from exc
    if not isinstance(rule, dict):
        raise ValueError("--rule-json debe ser un objeto JSON")
    result = _lazy("forecasts").add_forecast(
        runtime,
        question=args.question,
        outcomes=outcomes,
        probabilities=probabilities,
        resolves_on=args.resolves_on,
        rule=rule,
    )
    return 0, {"status": "ok", "result": result}


def _forecast_resolve(runtime: Path, _args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    return 0, {"status": "ok", "result": _lazy("forecasts").resolve_due(runtime)}


_HANDLERS: dict[str, Callable[[Path, argparse.Namespace], tuple[int, dict[str, Any]]]] = {
    "tes-update": _update,
    "tes-analytics": _analytics,
    "tes-catalog-build": _catalog_build,
    "tes-monitor": _monitor,
    "tes-export": _export,
    "tes-verify": _verify,
    "tes-forecast-add": _forecast_add,
    "tes-forecast-resolve": _forecast_resolve,
}


def dispatch(args: argparse.Namespace, runtime_root: Path) -> int | None:
    """Run a `tes-*` command; None when `args.command` is not one of ours."""
    handler = _HANDLERS.get(args.command)
    if handler is None:
        return None
    try:
        code, payload = handler(runtime_root, args)
    except Exception as exc:  # noqa: BLE001 - every failure is one JSON object and exit 2
        _emit({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        return 2
    payload.update(recommendation=None, investment_ready=False, live_trading=False)
    _emit(payload)
    return code
