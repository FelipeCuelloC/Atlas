import { useEffect, useRef, useState } from "react";
import { atlasApi } from "../api";
import { ago, duration, stamp } from "../format";
import { useApi } from "../hooks";
import type { ActivityResponse, JobRun, JobSpec } from "../types";
import { Loadable, Panel } from "../ui";
import { taskResult } from "./Monitor";

export function runStatus(run: JobRun) {
  if (run.status === "running") return <span className="warn">corriendo</span>;
  if (run.status === "succeeded") return <span className="up">terminó bien</span>;
  if (run.status === "interrupted") return <span className="down">interrumpido</span>;
  return <span className="down">falló (código {run.exit_code})</span>;
}

const STEP_MARK: Record<string, string> = { ok: "✓", failed: "✗", running: "▶", pending: "·", skipped: "–", interrupted: "✗" };
const FROZEN_REASON = "Congelado: el foco del proyecto es la renta fija colombiana.";
const isTes = (job: JobSpec) => (job.group ? job.group === "tes" : job.job_id.startsWith("tes-"));

function JobTable({ jobs, disabled, onRun }: { jobs: JobSpec[]; disabled: boolean; onRun: (jobId: string) => void }) {
  return (
    <table className="data">
      <thead><tr><th className="left">Trabajo</th><th className="left">Qué hace</th><th>Dura</th><th>Red</th><th /></tr></thead>
      <tbody>
        {jobs.map((job) => (
          <tr key={job.job_id} className={job.frozen ? "dim" : ""}>
            <td className="left"><b>{job.label}</b><br /><span className="dim mono">run {job.job_id}</span></td>
            <td className="left wrap">{job.description}<br /><span className="dim">Escribe: {job.writes}</span>
              {job.frozen ? <><br /><span className="warn">{job.frozen_reason ?? FROZEN_REASON}</span></> : null}</td>
            <td>~{job.typical_minutes} min</td>
            <td>{job.network ? "sí" : "no"}</td>
            <td>{job.frozen ? <span className="tag">congelado</span> : <button className="primary" disabled={disabled} onClick={() => onRun(job.job_id)}>Correr</button>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function JobsScreen({ activity, onRun, frozen }: {
  activity: ActivityResponse | null;
  onRun: (jobId: string) => void;
  frozen: boolean;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const shownId = picked ?? activity?.running?.run_id ?? activity?.recent[0]?.run_id ?? "";
  const shown = activity?.recent.find((run) => run.run_id === shownId) ?? null;
  const live = shown?.status === "running";
  const log = useApi((signal) => atlasApi.jobLog(shownId, signal), `${shownId}:${shown?.status ?? ""}`, live ? 1500 : 0, shownId !== "");
  const logBox = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (live && logBox.current) logBox.current.scrollTop = logBox.current.scrollHeight;
  }, [log.data, live]);
  // A new launch should take over the log view.
  useEffect(() => { if (activity?.running) setPicked(null); }, [activity?.running?.run_id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!activity) return <div className="empty error">Sin conexión con el servidor local.</div>;
  const busy = activity.state !== "idle";
  const tes = activity.catalog.filter(isTes);
  const legacy = activity.catalog.filter((job) => !isTes(job));

  return (
    <div className="grid two-grid">
      <Panel title="Trabajos TES" aside={!activity.jobs_enabled ? <span className="down">{activity.jobs_disabled_reason}</span> : busy ? <span className="warn">ocupado: un trabajo a la vez</span> : null}>
        <JobTable jobs={tes} disabled={busy || !activity.jobs_enabled} onRun={onRun} />
        <p className="note">Ninguno envía órdenes ni toca dinero. Las aprobaciones y cuarentenas no están aquí: van por consola con tu identidad.</p>
      </Panel>

      <Panel title="Tareas programadas de Windows">
        <table className="data">
          <thead><tr><th className="left">Tarea</th><th>Última</th><th>Resultado</th><th>Próxima</th></tr></thead>
          <tbody>
            {activity.scheduled.map((task) => (
              <tr key={task.name}>
                <td className="left">{task.name}</td><td>{stamp(task.last_run)}</td>
                <td>{taskResult(task.state, task.last_result)}</td><td>{stamp(task.next_run)} <span className="dim">({ago(task.next_run)})</span></td>
              </tr>
            ))}
            {!activity.scheduled.length ? <tr><td className="left dim" colSpan={4}>Consultando…</td></tr> : null}
          </tbody>
        </table>
        <p className="note">Corren aunque Atlas esté cerrado, si el equipo está encendido a esa hora.</p>
      </Panel>

      <Panel className="span-2" title={shown ? `${shown.label} · ${stamp(shown.started_at)}` : "Salida"} aside={shown ? <>{runStatus(shown)} · {duration(shown.elapsed_seconds)}</> : null}>
        {shown ? (
          <>
            <ol className="steps">
              {shown.steps.map((step, index) => (
                <li key={index} className={step.status}>{STEP_MARK[step.status] ?? "·"} {step.label}{step.status === "failed" ? ` (código ${step.exit_code})` : ""}</li>
              ))}
            </ol>
            <Loadable state={log}>{(data) => (
              <pre className="log" ref={logBox}>{data.truncated ? "… (inicio recortado)\n" : ""}{data.log || "Sin salida todavía."}</pre>
            )}</Loadable>
          </>
        ) : <div className="empty">Aún no se ha lanzado ningún trabajo desde el terminal.</div>}
      </Panel>

      <Panel title="Historial">
        <table className="data clickable">
          <thead><tr><th className="left">Trabajo</th><th>Inicio</th><th>Duración</th><th>Resultado</th></tr></thead>
          <tbody>
            {activity.recent.map((run) => (
              <tr key={run.run_id} className={run.run_id === shownId ? "selected" : ""} onClick={() => setPicked(run.run_id)}>
                <td className="left">{run.label}</td><td>{stamp(run.started_at)}</td><td>{duration(run.elapsed_seconds)}</td><td>{runStatus(run)}</td>
              </tr>
            ))}
            {!activity.recent.length ? <tr><td className="left dim" colSpan={4}>Vacío.</td></tr> : null}
          </tbody>
        </table>
      </Panel>

      {legacy.length ? (
        <Panel className="span-2" title="Trabajos heredados">
          <JobTable jobs={legacy} disabled={busy || !activity.jobs_enabled} onRun={onRun} />
        </Panel>
      ) : null}

      {frozen ? (
        <p className="legacy-link span-2 dim">Historial heredado (solo lectura): <a href="#/quant">Quant</a> · <a href="#/phase4">Fase 4</a></p>
      ) : null}
    </div>
  );
}
