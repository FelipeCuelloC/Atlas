"""The research factory: pick the next untried experiment, run it, record it, repeat.

Order is refute first: attack what Atlas already believes, then measure risk, then test
signals, and only then build portfolios. The loop cannot change the bar, the space or any
configuration; the most it can produce is a proposal for human review.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atlas_finance import __version__
from atlas_finance.lab import ledger
from atlas_finance.lab.data import LabDataError, Panel, load_panel
from atlas_finance.lab.experiments import Context, Spec, load_quant_oos, run

HEARTBEAT_NAME = "lab_heartbeat.json"
LOCK_NAME = "lab_worker.lock"
STOP_NAME = "lab_stop"
FAMILY_ORDER = ("refute", "risk", "signal_ic", "portfolio")
HEARTBEAT_STALE_SECONDS = 180


class LabError(RuntimeError):
    """The factory cannot run."""


@dataclass(frozen=True)
class LabConfig:
    universes: tuple[str, ...]
    signals: tuple[str, ...]
    ic_horizons: tuple[int, ...]
    top: tuple[int, ...]
    schemes: tuple[str, ...]
    rebalance: tuple[int, ...]
    cost_bps: float
    stress_cost_bps: float
    weight_cap: float
    refute_attacks: tuple[str, ...]
    bar: dict[str, Any]
    maximum_trials_per_day: int
    idle_poll_seconds: int
    pause_on_battery: bool


def load_config(path: Path) -> LabConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        portfolio = payload["portfolio"]
        budget = payload["budget"]
        config = LabConfig(
            universes=tuple(payload["universes"]),
            signals=tuple(payload["signals"]),
            ic_horizons=tuple(int(value) for value in payload["ic_horizons_sessions"]),
            top=tuple(int(value) for value in portfolio["top"]),
            schemes=tuple(portfolio["schemes"]),
            rebalance=tuple(int(value) for value in portfolio["rebalance_sessions"]),
            cost_bps=float(portfolio["cost_bps"]),
            stress_cost_bps=float(portfolio["stress_cost_bps"]),
            weight_cap=float(portfolio["weight_cap"]),
            refute_attacks=tuple(payload["refute_attacks"]),
            bar=dict(payload["bar"]),
            maximum_trials_per_day=int(budget["maximum_trials_per_day"]),
            idle_poll_seconds=int(budget["idle_poll_seconds"]),
            pause_on_battery=bool(budget["pause_on_battery"]),
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise LabError(f"invalid research lab configuration: {exc}") from exc
    if payload.get("policy") != ledger.POLICY:
        raise LabError(f"research lab policy must be {ledger.POLICY}")
    if not 0 < config.weight_cap <= 0.4:
        raise LabError("weight_cap must stay within the 40 % position limit")
    if config.maximum_trials_per_day < 1 or config.idle_poll_seconds < 5:
        raise LabError("lab budget is out of range")
    return config


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _latest_quant_directory(runtime_root: Path) -> Path | None:
    root = runtime_root / "artifacts" / "quant"
    if not root.is_dir():
        return None
    for directory in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True):
        if (directory / "summary.json").is_file():
            return directory
    return None


def build_context(
    runtime_root: Path, config: LabConfig, watchlist_path: Path, panel: Panel
) -> Context:
    watchlist = [str(ticker).upper() for ticker in _load_json(watchlist_path).get("tickers", [])]
    context = Context(
        panel=panel,
        universes={"watchlist": watchlist, "all_stored": list(panel.symbols)},
        cost_bps=config.cost_bps,
        stress_cost_bps=config.stress_cost_bps,
        weight_cap=config.weight_cap,
    )
    quant = _latest_quant_directory(runtime_root)
    if quant is not None:
        summary = _load_json(quant / "summary.json")
        context.quant_run_id = summary.get("run_id")
        context.quant_oos = load_quant_oos(quant)
        positions = (summary.get("latest_portfolio") or {}).get("positions", [])
        context.model_weights = {
            str(item["symbol"]): float(item["target_weight"])
            for item in positions
            if isinstance(item, dict) and "symbol" in item
        }
    return context


def build_space(config: LabConfig, context: Context) -> list[Spec]:
    """The whole declared space in the order it will be attempted."""
    space: list[Spec] = []
    for strategy in sorted(context.quant_oos):
        for attack in config.refute_attacks:
            space.append(
                Spec(
                    "refute",
                    f"{strategy} · {attack}",
                    {"strategy_id": strategy, "attack": attack, "quant_run": context.quant_run_id},
                )
            )
    space.append(Spec("risk", "diversificación", {"kind": "diversification"}))
    space.append(Spec("risk", "cointegración", {"kind": "cointegration_scan"}))
    for symbol in context.universes["watchlist"]:
        space.append(Spec("risk", f"GARCH {symbol}", {"kind": "garch", "symbol": symbol}))
        space.append(Spec("risk", f"beta {symbol}", {"kind": "market_beta", "symbol": symbol}))
    for universe in config.universes:
        for name in config.signals:
            for horizon in config.ic_horizons:
                space.append(
                    Spec(
                        "signal_ic",
                        f"{name} · {horizon}s · {universe}",
                        {"signal": name, "horizon": horizon, "universe": universe},
                    )
                )
    for universe in config.universes:
        for name in config.signals:
            for top in config.top:
                for scheme in config.schemes:
                    for rebalance in config.rebalance:
                        space.append(
                            Spec(
                                "portfolio",
                                f"{name} · top {top} · {scheme} · {rebalance}s · {universe}",
                                {
                                    "signal": name,
                                    "top": top,
                                    "scheme": scheme,
                                    "rebalance": rebalance,
                                    "universe": universe,
                                    "cost_bps": config.cost_bps,
                                    "stress_cost_bps": config.stress_cost_bps,
                                    "weight_cap": config.weight_cap,
                                },
                            )
                        )
    return space


def trial_id(spec: Spec, panel: Panel) -> str:
    return f"{spec.spec_hash[:16]}-{panel.fingerprint[:12]}"


# ---- heartbeat and locking -----------------------------------------------------------


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    for attempt in range(5):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05)


def heartbeat(runtime_root: Path, state: str, **fields: Any) -> None:
    _write_json(
        runtime_root / "state" / HEARTBEAT_NAME,
        {
            "state": state,
            "pid": os.getpid(),
            "updated_at": datetime.now(UTC).isoformat(),
            "code_version": __version__,
            **fields,
        },
    )


def on_battery() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    class PowerStatus(ctypes.Structure):
        _fields_ = [
            ("ac_line", ctypes.c_ubyte),
            ("battery_flag", ctypes.c_ubyte),
            ("battery_percent", ctypes.c_ubyte),
            ("reserved", ctypes.c_ubyte),
            ("lifetime", ctypes.c_ulong),
            ("full_lifetime", ctypes.c_ulong),
        ]

    status = PowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return False
    return status.ac_line == 0


def lower_priority() -> None:
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ctypes.windll.kernel32.SetPriorityClass(handle, 0x4000)  # BELOW_NORMAL


def _job_running(runtime_root: Path) -> bool:
    return (runtime_root / "jobs" / "active.json").is_file()


# ---- running -------------------------------------------------------------------------


def _done_today(records: list[dict[str, Any]], now: datetime) -> int:
    today = now.date().isoformat()
    return sum(1 for record in ledger.results(records) if str(record["recorded_at"])[:10] == today)


def run_batch(
    runtime_root: Path,
    config: LabConfig,
    watchlist_path: Path,
    *,
    maximum_trials: int,
    should_stop: Callable[[], bool] = lambda: False,
    report: Callable[..., None] | None = None,
) -> dict[str, Any]:
    """Run up to `maximum_trials` pending experiments for the data currently stored."""
    panel = load_panel(runtime_root)
    context = build_context(runtime_root, config, watchlist_path, panel)
    space = build_space(config, context)
    records = ledger.read_ledger(ledger.ledger_path(runtime_root))
    finished = {record["trial_id"] for record in ledger.results(records)}
    pending = [spec for spec in space if trial_id(spec, panel) not in finished]
    executed = failed = 0
    for spec in pending[:maximum_trials]:
        if should_stop():
            break
        identity = trial_id(spec, panel)
        base = {
            "trial_id": identity,
            "spec_hash": spec.spec_hash,
            "family": spec.family,
            "name": spec.name,
            "params": spec.params,
            "data_fingerprint": panel.fingerprint,
            "data_end": panel.data_end,
            "code_version": __version__,
        }
        if report:
            report(
                "running",
                current={"family": spec.family, "name": spec.name},
                pending=len(pending) - executed,
                space=len(space),
                data_end=panel.data_end,
            )
        ledger.append(runtime_root, {**base, "phase": "intent"})
        started = time.monotonic()
        try:
            outcome: dict[str, Any] = {"status": "ok", "metrics": run(spec, context)}
        except Exception as exc:  # noqa: BLE001 - a failed trial is evidence, not a crash
            failed += 1
            outcome = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        ledger.append(
            runtime_root,
            {
                **base,
                "phase": "result",
                "duration_seconds": round(time.monotonic() - started, 3),
                **outcome,
            },
        )
        executed += 1
    return {
        "executed": executed,
        "failed": failed,
        "pending": max(0, len(pending) - executed),
        "space": len(space),
        "data_end": panel.data_end,
    }


def run_loop(
    runtime_root: Path,
    config_path: Path,
    watchlist_path: Path,
    *,
    parent_pid: int | None = None,
) -> int:
    """Work while there is something untried; sleep when there is not.

    Exits on the stop file, or when the window that started it is gone.
    """
    from atlas_finance import project_focus
    from atlas_finance.jobs import _pid_alive

    if project_focus.load_focus().freeze_legacy:
        return 0

    state_root = runtime_root / "state"
    state_root.mkdir(parents=True, exist_ok=True)
    lock = state_root / LOCK_NAME
    owner = _load_json(lock).get("pid")
    if isinstance(owner, int) and owner != os.getpid() and _pid_alive(owner):
        return 0  # another worker already runs
    _write_json(lock, {"pid": os.getpid()})
    stop = state_root / STOP_NAME
    stop.unlink(missing_ok=True)
    # This process is the only lab writer, so an append lock left by a killed worker is stale.
    stale = ledger.ledger_path(runtime_root)
    stale.with_suffix(stale.suffix + ".append.lock").unlink(missing_ok=True)
    lower_priority()

    def stopped() -> bool:
        from atlas_finance import project_focus

        return (
            project_focus.load_focus().freeze_legacy
            or stop.is_file()
            or (parent_pid is not None and not _pid_alive(parent_pid))
        )

    def report(state: str, **fields: Any) -> None:
        heartbeat(runtime_root, state, **fields)

    poll_seconds = 60
    try:
        while not stopped():
            try:
                config = load_config(config_path)
                poll_seconds = config.idle_poll_seconds
                records = ledger.read_ledger(ledger.ledger_path(runtime_root))
                budget = config.maximum_trials_per_day - _done_today(records, datetime.now(UTC))
                if config.pause_on_battery and on_battery():
                    report(
                        "paused_battery", detail="En batería; se reanuda al conectar el cargador."
                    )
                elif _job_running(runtime_root):
                    report("waiting_job", detail="Esperando a que termine el trabajo en curso.")
                elif budget <= 0:
                    report("budget_spent", detail="Presupuesto diario de experimentos agotado.")
                else:
                    summary = run_batch(
                        runtime_root,
                        config,
                        watchlist_path,
                        maximum_trials=min(budget, 25),
                        should_stop=lambda: stopped() or _job_running(runtime_root),
                        report=report,
                    )
                    if summary["pending"]:
                        continue  # more to do right now
                    report(
                        "idle",
                        detail=(
                            f"Los {summary['space']} experimentos ya corrieron con datos al "
                            f"{summary['data_end']}. Reanuda cuando lleguen precios nuevos."
                        ),
                        pending=0,
                        space=summary["space"],
                        data_end=summary["data_end"],
                    )
            except (LabError, LabDataError, ledger.LabLedgerError) as exc:
                report("error", detail=str(exc))
            for _ in range(poll_seconds):
                if stopped():
                    break
                time.sleep(1)
    finally:
        heartbeat(runtime_root, "stopped", detail="El laboratorio se detuvo con la aplicación.")
        if _load_json(lock).get("pid") == os.getpid():
            lock.unlink(missing_ok=True)
        stop.unlink(missing_ok=True)
    return 0


def request_stop(runtime_root: Path) -> None:
    (runtime_root / "state").mkdir(parents=True, exist_ok=True)
    (runtime_root / "state" / STOP_NAME).write_text("stop", encoding="utf-8")


def status(runtime_root: Path, *, now: datetime | None = None) -> dict[str, Any]:
    """What the factory is doing, with a stale heartbeat reported as not running."""
    from atlas_finance.jobs import _pid_alive

    now = now or datetime.now(UTC)
    beat = _load_json(runtime_root / "state" / HEARTBEAT_NAME)
    state = str(beat.get("state", "never_started"))
    alive = isinstance(beat.get("pid"), int) and _pid_alive(beat["pid"])
    updated = beat.get("updated_at")
    age = (
        (now - datetime.fromisoformat(updated)).total_seconds()
        if isinstance(updated, str)
        else None
    )
    if state not in {"never_started", "stopped"} and not alive:
        state = "stopped"
    elif state == "running" and age is not None and age > HEARTBEAT_STALE_SECONDS:
        state = "stalled"
    return {
        "schema_version": 1,
        "state": state,
        "worker_alive": bool(alive),
        "updated_at": updated,
        "current": beat.get("current") if state == "running" else None,
        "detail": beat.get("detail"),
        "pending": beat.get("pending"),
        "space": beat.get("space"),
        "data_end": beat.get("data_end"),
        "recommendation": None,
        "live_trading": False,
    }
