"""Run the fixed catalogue of Atlas jobs from the terminal, one at a time.

The catalogue is closed: a request names a job, never a command. Owner-identity actions
(quarantine, retirement, approvals, role enrolment) are deliberately absent.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEDULED_TASK_PATTERN = "Atlas*"
SCHEDULED_TASK_TTL_SECONDS = 60.0
LOG_TAIL_BYTES = 64_000
HISTORY_LIMIT = 30


class JobError(RuntimeError):
    """A job request cannot be honoured."""


class JobsDisabled(JobError):
    """This server was started without permission to launch jobs."""


class JobBusy(JobError):
    """Another job is still running."""


class JobNotFound(JobError):
    """The job or run does not exist."""


@dataclass(frozen=True)
class JobStep:
    label: str
    # Tokens may use {python}, {powershell}, {source} and {runtime}.
    argv: tuple[str, ...]


@dataclass(frozen=True)
class JobSpec:
    job_id: str
    label: str
    description: str
    steps: tuple[JobStep, ...]
    network: bool
    writes: str
    typical_minutes: int


def _module(*args: str) -> tuple[str, ...]:
    return ("{python}", "-m", "atlas_finance", "--runtime", "{runtime}", *args)


def _script(name: str, *args: str) -> tuple[str, ...]:
    return (
        "{powershell}",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        "{source}\\scripts\\" + name,
        *args,
    )


_PRICES = JobStep("Precios, SEC e investigación", _script("run-daily.ps1", "-Runtime", "{runtime}"))
_TERMINAL = JobStep("Índice de cobertura", _module("terminal"))
_OPS = JobStep("Quant y operación de investigación", _module("research-ops"))
_PHASE4 = JobStep("Ciclo paper de Fase 4", _module("phase4-run"))
_REFERENCE = JobStep("Referencia prospectiva de igual peso", _module("reference-run"))

_TES_UPDATE = JobStep("Actualizar fuentes TES", _module("tes-update"))
_TES_ANALYTICS = JobStep("Analítica TES", _module("tes-analytics"))
_TES_CATALOG = JobStep("Catálogo de productos", _module("tes-catalog-build"))
_TES_FORECAST_RESOLVE = JobStep("Resolver pronósticos vencidos", _module("tes-forecast-resolve"))
# No --allow-stale: a refusal over stale data must fail the job visibly.
_TES_MONITOR = JobStep("Monitor semanal", _module("tes-monitor"))
_TES_EXPORT = JobStep("Paquete para ColPulse", _module("tes-export"))

# Forecast issuance (tes-forecast-add) is deliberately not a job: a human issues forecasts.
TES_JOB_IDS = frozenset({"tes-update", "tes-build", "tes-monitor", "tes-export", "tes-weekly"})

JOB_CATALOG: dict[str, JobSpec] = {
    spec.job_id: spec
    for spec in (
        JobSpec(
            "tes-update",
            "Actualizar TES",
            "Importa la bandeja de exportaciones oficiales y consulta las fuentes públicas "
            "TES; tolera fuentes caídas y lo reporta.",
            (_TES_UPDATE,),
            network=True,
            writes="almacén de renta fija",
            typical_minutes=1,
        ),
        JobSpec(
            "tes-build",
            "Construir analítica TES",
            "Sella la analítica y el catálogo de productos desde los datos guardados.",
            (_TES_ANALYTICS, _TES_CATALOG),
            network=False,
            writes="analítica y catálogo sellados",
            typical_minutes=1,
        ),
        JobSpec(
            "tes-monitor",
            "Monitor semanal TES",
            "Sella el monitor semanal (página y tarjeta); rechaza datos desactualizados.",
            (_TES_MONITOR,),
            network=False,
            writes="monitor semanal sellado",
            typical_minutes=1,
        ),
        JobSpec(
            "tes-export",
            "Exportar a ColPulse",
            "Escribe el paquete de archivos que ColPulse ingiere; no publica nada por sí solo.",
            (_TES_EXPORT,),
            network=False,
            writes="paquete de exportación",
            typical_minutes=1,
        ),
        JobSpec(
            "tes-weekly",
            "Ciclo semanal TES",
            "Actualiza, construye analítica y catálogo, resuelve pronósticos vencidos, sella "
            "el monitor y exporta el paquete.",
            (
                _TES_UPDATE,
                _TES_ANALYTICS,
                _TES_CATALOG,
                _TES_FORECAST_RESOLVE,
                _TES_MONITOR,
                _TES_EXPORT,
            ),
            network=True,
            writes="almacén, analítica, catálogo, pronósticos, monitor, exportación",
            typical_minutes=4,
        ),
        JobSpec(
            "prices",
            "Actualizar datos",
            "Descarga precios (Tiingo) y presentaciones (SEC) de la watchlist y regenera "
            "la investigación por empresa.",
            (_PRICES, _TERMINAL),
            network=True,
            writes="precios, expedientes",
            typical_minutes=6,
        ),
        JobSpec(
            "ops",
            "Correr quant",
            "Corre el torneo de estrategias con los datos guardados, sella el pronóstico "
            "del día y actualiza la cartera sombra.",
            (_OPS, _REFERENCE),
            network=False,
            writes="corrida quant, pronóstico, cartera sombra",
            typical_minutes=4,
        ),
        JobSpec(
            "phase4",
            "Ciclo Fase 4",
            "Captura la sesión paper, reconcilia, revisa límites y evalúa la compuerta.",
            (_PHASE4, _REFERENCE),
            network=False,
            writes="sesiones paper, compuerta",
            typical_minutes=1,
        ),
        JobSpec(
            "cycle",
            "Ciclo completo",
            "Datos, quant y Fase 4 en orden. Es lo que deben dejar hecho las tareas "
            "programadas cada noche.",
            (_PRICES, _TERMINAL, _OPS, _PHASE4, _REFERENCE),
            network=True,
            writes="todo lo anterior",
            typical_minutes=11,
        ),
        JobSpec(
            "world",
            "Inteligencia mundial",
            "Reconstruye el grafo de eventos, comercio y exposición desde fuentes públicas.",
            (
                JobStep(
                    "Grafo y agentes", _script("run-stage19-world.ps1", "-Runtime", "{runtime}")
                ),
            ),
            network=True,
            writes="corrida mundial",
            typical_minutes=8,
        ),
    )
}


def _now() -> datetime:
    return datetime.now(UTC)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    kernel32.GetExitCodeProcess.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_uint32()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8"
    )
    for attempt in range(5):
        try:
            temporary.replace(path)
            return
        except PermissionError:  # a reader has the file open for an instant on Windows
            if attempt == 4:
                raise
            time.sleep(0.05)


def _read_json(path: Path) -> dict[str, Any] | None:
    for attempt in range(5):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, json.JSONDecodeError):
            # The writer is replacing the file this instant; a miss here must not look
            # like "no job is running".
            if attempt == 4:
                return None
            time.sleep(0.05)
            continue
        return payload if isinstance(payload, dict) else None
    return None


class JobManager:
    """Launch catalogue jobs as child processes and report what is running."""

    def __init__(
        self,
        runtime_root: Path,
        *,
        source_root: Path | None,
        enabled: bool,
        catalog: Mapping[str, JobSpec] | None = None,
        python: Path | None = None,
    ) -> None:
        self.runtime_root = runtime_root.resolve()
        self.jobs_root = self.runtime_root / "jobs"
        self.lock_path = self.jobs_root / "active.json"
        self.source_root = source_root.resolve() if source_root else None
        self.catalog = dict(JOB_CATALOG if catalog is None else catalog)
        self._python = python
        self._guard = threading.Lock()
        self._scheduled: tuple[float, list[dict[str, object]]] | None = None
        self._scheduled_refreshing = False
        self.disabled_reason: str | None = None
        if not enabled:
            self.disabled_reason = "Este servidor es de solo lectura; abre Atlas desde su icono."
        elif self.source_root is None or not self.python_path().is_file():
            self.disabled_reason = (
                "No se encontró el entorno de Atlas (.venv) para lanzar trabajos."
            )

    @property
    def enabled(self) -> bool:
        return self.disabled_reason is None

    def python_path(self) -> Path:
        if self._python is not None:
            return self._python
        assert self.source_root is not None
        name = "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
        return self.source_root / ".venv" / name

    # ---- launching -----------------------------------------------------------------

    def start(self, job_id: str) -> dict[str, object]:
        if not self.enabled:
            raise JobsDisabled(self.disabled_reason or "jobs are disabled")
        from atlas_finance import project_focus

        try:
            focus = project_focus.load_focus()
        except project_focus.FocusError as exc:
            raise JobsDisabled(str(exc)) from exc
        if focus.freeze_legacy and job_id in project_focus.FROZEN_JOBS:
            raise JobsDisabled(f"Trabajo congelado: {job_id}. Atlas prioriza el monitor TES.")
        spec = self.catalog.get(job_id)
        if spec is None:
            raise JobNotFound(f"unknown job: {job_id}")
        with self._guard:
            running = self._running_record()
            if running is not None:
                raise JobBusy(f"{running.get('label')} sigue corriendo")
            external = [
                str(task.get("name"))
                for task in self.scheduled_tasks()
                if task.get("state") == "Running"
            ]
            if external:
                raise JobBusy(f"la tarea programada {external[0]} está corriendo")
            started = _now()
            run_id = f"job-{started.strftime('%Y%m%dT%H%M%S%fZ')}-{job_id}"
            directory = self.jobs_root / run_id
            directory.mkdir(parents=True, exist_ok=False)
            record: dict[str, Any] = {
                "run_id": run_id,
                "job_id": job_id,
                "label": spec.label,
                "status": "running",
                "started_at": started.isoformat(),
                "finished_at": None,
                "exit_code": None,
                "owner_pid": os.getpid(),
                "step_index": 0,
                "steps": [
                    {"label": step.label, "status": "pending", "exit_code": None}
                    for step in spec.steps
                ],
            }
            _write_json(directory / "job.json", record)
            _write_json(self.lock_path, {"run_id": run_id, "owner_pid": os.getpid()})
        threading.Thread(target=self._execute, args=(spec, directory, record), daemon=True).start()
        return self._public(record)

    def _execute(self, spec: JobSpec, directory: Path, record: dict[str, Any]) -> None:
        log_path = directory / "output.log"
        exit_code = 0
        try:
            with log_path.open("ab") as log:
                for index, step in enumerate(spec.steps):
                    record["step_index"] = index
                    record["steps"][index]["status"] = "running"
                    record["steps"][index]["started_at"] = _now().isoformat()
                    _write_json(directory / "job.json", record)
                    log.write(f"\n=== {step.label} · {_now().isoformat()} ===\n".encode())
                    log.flush()
                    exit_code = self._run_step(step, log)
                    record["steps"][index]["exit_code"] = exit_code
                    record["steps"][index]["finished_at"] = _now().isoformat()
                    record["steps"][index]["status"] = "ok" if exit_code == 0 else "failed"
                    if exit_code != 0:
                        for later in record["steps"][index + 1 :]:
                            later["status"] = "skipped"
                        break
        except OSError as exc:
            exit_code = -1
            record["error"] = str(exc)
        record["status"] = "succeeded" if exit_code == 0 else "failed"
        record["exit_code"] = exit_code
        record["finished_at"] = _now().isoformat()
        _write_json(directory / "job.json", record)
        with self._guard:
            lock = _read_json(self.lock_path)
            if lock and lock.get("run_id") == record["run_id"]:
                self.lock_path.unlink(missing_ok=True)

    def _run_step(self, step: JobStep, log: Any) -> int:
        tokens = {
            "python": str(self.python_path()),
            "powershell": "powershell.exe",
            "source": str(self.source_root),
            "runtime": str(self.runtime_root),
        }
        argv = [token.format(**tokens) for token in step.argv]
        environment = dict(os.environ)
        environment.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
        # The frozen desktop shell must not leak its own interpreter paths into the child.
        for name in ("PYTHONHOME", "PYTHONPATH"):
            environment.pop(name, None)
        if getattr(sys, "frozen", False) and sys.platform == "win32":
            import ctypes

            # PyInstaller points the DLL search path at its bundle; children inherit it.
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            completed = subprocess.run(  # noqa: S603 - argv comes from the closed catalogue
                argv,
                cwd=self.source_root,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=environment,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
        except OSError as exc:
            log.write(f"No se pudo iniciar el paso: {exc}\n".encode())
            return -1
        return completed.returncode

    # ---- reading -------------------------------------------------------------------

    def _running_record(self) -> dict[str, Any] | None:
        lock = _read_json(self.lock_path)
        if not lock:
            return None
        directory = self.jobs_root / str(lock.get("run_id"))
        record = _read_json(directory / "job.json")
        owner_alive = _pid_alive(int(lock.get("owner_pid", 0)))
        if record is None and owner_alive:
            # Locked but unreadable: assume busy rather than start a second job.
            return {
                "run_id": lock.get("run_id"),
                "label": "Trabajo en curso",
                "status": "running",
                "step_index": 0,
                "steps": [],
            }
        if record and record.get("status") == "running":
            if owner_alive:
                return record
            # The window that launched it was closed mid-run.
            record["status"] = "interrupted"
            record["finished_at"] = _now().isoformat()
            for step in record.get("steps", []):
                if step.get("status") in {"running", "pending"}:
                    step["status"] = "interrupted"
            _write_json(directory / "job.json", record)
        self.lock_path.unlink(missing_ok=True)
        return None

    def history(self, limit: int = HISTORY_LIMIT) -> list[dict[str, object]]:
        if not self.jobs_root.is_dir():
            return []
        records = []
        for directory in sorted(
            (path for path in self.jobs_root.iterdir() if path.is_dir()), reverse=True
        )[:limit]:
            record = _read_json(directory / "job.json")
            if record:
                records.append(self._public(record))
        return records

    def log_tail(self, run_id: str, *, max_bytes: int = LOG_TAIL_BYTES) -> dict[str, object]:
        directory = (self.jobs_root / run_id).resolve()
        if directory.parent != self.jobs_root.resolve() or not directory.is_dir():
            raise JobNotFound(f"unknown job run: {run_id}")
        record = _read_json(directory / "job.json")
        if record is None:
            raise JobNotFound(f"unknown job run: {run_id}")
        text = ""
        truncated = False
        log_path = directory / "output.log"
        if log_path.is_file():
            size = log_path.stat().st_size
            with log_path.open("rb") as handle:
                if size > max_bytes:
                    handle.seek(size - max_bytes)
                    truncated = True
                text = handle.read().decode("utf-8", errors="replace")
        return {
            "schema_version": 1,
            "run": self._public(record),
            "log": text,
            "truncated": truncated,
        }

    def activity(self) -> dict[str, object]:
        with self._guard:
            running = self._running_record()
        scheduled = self.scheduled_tasks()
        external = [task for task in scheduled if task.get("state") == "Running"]
        state = "running" if running else "external" if external else "idle"
        history = self.history()
        frozen_jobs = self._frozen_job_ids()
        return {
            "schema_version": 1,
            "observed_at": _now().isoformat(),
            "state": state,
            "running": self._public(running) if running else None,
            "external_running": [task.get("name") for task in external],
            "last_finished": next((run for run in history if run.get("status") != "running"), None),
            "recent": history,
            "scheduled": scheduled,
            "jobs_enabled": self.enabled,
            "jobs_disabled_reason": self.disabled_reason,
            "catalog": [
                {
                    "job_id": spec.job_id,
                    "label": spec.label,
                    "description": spec.description,
                    "steps": [step.label for step in spec.steps],
                    "network": spec.network,
                    "writes": spec.writes,
                    "typical_minutes": spec.typical_minutes,
                    "frozen": spec.job_id in frozen_jobs,
                    "group": "tes" if spec.job_id in TES_JOB_IDS else "legacy",
                }
                for spec in self.catalog.values()
            ],
            "live_trading": False,
        }

    @staticmethod
    def _frozen_job_ids() -> frozenset[str]:
        """Legacy jobs blocked right now; an unreadable policy fails closed (frozen)."""
        from atlas_finance import project_focus

        try:
            active = project_focus.load_focus().freeze_legacy
        except project_focus.FocusError:
            active = True
        return project_focus.FROZEN_JOBS if active else frozenset()

    @staticmethod
    def _public(record: Mapping[str, Any]) -> dict[str, object]:
        public = {key: value for key, value in record.items() if key != "owner_pid"}
        started = record.get("started_at")
        finished = record.get("finished_at")
        if isinstance(started, str):
            end = datetime.fromisoformat(finished) if isinstance(finished, str) else _now()
            public["elapsed_seconds"] = max(
                0, int((end - datetime.fromisoformat(started)).total_seconds())
            )
        return public

    # ---- Windows scheduled tasks ---------------------------------------------------

    def scheduled_tasks(self) -> list[dict[str, object]]:
        """Last known state of the nightly tasks; refreshed in the background."""
        if sys.platform != "win32":
            return []
        cached = self._scheduled
        fresh = cached is not None and time.monotonic() - cached[0] < SCHEDULED_TASK_TTL_SECONDS
        if not fresh and not self._scheduled_refreshing:
            self._scheduled_refreshing = True
            threading.Thread(target=self._refresh_scheduled, daemon=True).start()
        return cached[1] if cached else []

    def _refresh_scheduled(self) -> None:
        command = (
            f"Get-ScheduledTask -TaskName '{SCHEDULED_TASK_PATTERN}' -ErrorAction SilentlyContinue"
            " | ForEach-Object { $i = $_ | Get-ScheduledTaskInfo; [pscustomobject]@{"
            " name = $_.TaskName; state = [string]$_.State;"
            " last_run = if ($i.LastRunTime.Year -gt 2000)"
            " { $i.LastRunTime.ToUniversalTime().ToString('o') } else { $null };"
            " last_result = $i.LastTaskResult;"
            " next_run = if ($i.NextRunTime) { $i.NextRunTime.ToUniversalTime().ToString('o') }"
            " else { $null } } } | ConvertTo-Json -Compress"
        )
        tasks: list[dict[str, object]] = []
        try:
            completed = subprocess.run(  # noqa: S603 - fixed read-only query
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True,
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
            payload = json.loads(completed.stdout.decode("utf-8", errors="replace") or "[]")
            rows = payload if isinstance(payload, list) else [payload]
            tasks = [row for row in rows if isinstance(row, dict)]
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            tasks = []
        finally:
            self._scheduled = (time.monotonic(), tasks)
            self._scheduled_refreshing = False
