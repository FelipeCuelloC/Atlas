import { useMemo, useState } from "react";
import { Sparkline } from "../components/Charts";
import { ago, compact, day, isNumber, num, pct, stamp, tone } from "../format";
import type { ApiState } from "../hooks";
import type { ActivityResponse, MonitorResponse, MonitorRow } from "../types";
import { Loadable, Panel } from "../ui";

type SortKey = keyof MonitorRow;
const COLUMNS: { key: SortKey; label: string; title: string }[] = [
  { key: "symbol", label: "Ticker", title: "Símbolo" },
  { key: "close", label: "Cierre", title: "Último cierre sin ajustar" },
  { key: "last_date", label: "Fecha", title: "Fecha del último cierre guardado" },
  { key: "chg_1d", label: "1D", title: "Retorno ajustado de 1 sesión" },
  { key: "chg_5d", label: "5D", title: "Retorno ajustado de 5 sesiones" },
  { key: "chg_21d", label: "1M", title: "Retorno ajustado de 21 sesiones" },
  { key: "chg_63d", label: "3M", title: "Retorno ajustado de 63 sesiones" },
  { key: "chg_252d", label: "1A", title: "Retorno ajustado de 252 sesiones" },
  { key: "vol_21d", label: "Vol 1M", title: "Volatilidad anualizada de 21 sesiones" },
  { key: "vol_252d", label: "Vol 1A", title: "Volatilidad anualizada de 252 sesiones" },
  { key: "from_52w_high", label: "vs máx 52s", title: "Distancia al máximo de 52 semanas" },
  { key: "volume_vs_21d", label: "Volumen", title: "Volumen del día frente a su media de 21 sesiones" },
  { key: "model_weight", label: "Peso modelo", title: "Peso en la última cartera simulada" },
];

export function MonitorScreen({ monitor, activity, onOpen, onRun }: {
  monitor: ApiState<MonitorResponse>;
  activity: ActivityResponse | null;
  onOpen: (ticker: string) => void;
  onRun: (jobId: string) => void;
}) {
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "symbol", desc: false });
  const rows = useMemo(() => {
    const list = [...(monitor.data?.rows ?? [])];
    list.sort((a, b) => {
      const left = a[sort.key];
      const right = b[sort.key];
      if (left == null) return 1;
      if (right == null) return -1;
      const order = left < right ? -1 : left > right ? 1 : 0;
      return sort.desc ? -order : order;
    });
    return list;
  }, [monitor.data, sort]);
  const jobLabel = (jobId: string) => activity?.catalog.find((job) => job.job_id === jobId)?.label ?? jobId;
  const busy = activity?.state !== "idle";

  return (
    <div className="grid monitor-grid">
      <Panel title="Watchlist" aside={monitor.data ? (
        <span className="dim">
          sesión esperada {day(monitor.data.expected_session)}
          {monitor.data.warehouse === "busy" ? " · base ocupada, mostrando última lectura" : ""}
        </span>
      ) : null}>
        <Loadable state={monitor}>{() => (
          <table className="data clickable">
            <thead><tr>
              {COLUMNS.map((column) => (
                <th key={column.key} title={column.title} className={column.key === "symbol" ? "left" : ""}
                  onClick={() => setSort((current) => ({ key: column.key, desc: current.key === column.key ? !current.desc : column.key !== "symbol" }))}>
                  {column.label}{sort.key === column.key ? (sort.desc ? " ▾" : " ▴") : ""}
                </th>
              ))}
              <th title="Últimas 60 sesiones, cierre ajustado">60 ses.</th>
            </tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.symbol} onClick={() => onOpen(row.symbol)}>
                  <td className="left"><b>{row.symbol}</b> <span className="dim">{row.name}</span></td>
                  <td>{num(row.close)}</td>
                  <td className={(row.sessions_behind ?? 0) > 0 ? "down" : ""}
                    title={(row.sessions_behind ?? 0) > 0 ? `${row.sessions_behind} sesiones de atraso` : "Al día"}>
                    {day(row.last_date)}{(row.sessions_behind ?? 0) > 0 ? ` −${row.sessions_behind}` : ""}
                  </td>
                  {(["chg_1d", "chg_5d", "chg_21d", "chg_63d", "chg_252d"] as const).map((key) => (
                    <td key={key} className={tone(row[key])}>{pct(row[key], 1, true)}</td>
                  ))}
                  <td>{pct(row.vol_21d, 0)}</td>
                  <td>{pct(row.vol_252d, 0)}</td>
                  <td className={tone(row.from_52w_high)}>{pct(row.from_52w_high)}</td>
                  <td title={`${compact(row.volume)} acciones`}>{isNumber(row.volume_vs_21d) ? `${num(row.volume_vs_21d, 2)}×` : "—"}</td>
                  <td>{isNumber(row.model_weight) ? <b>{pct(row.model_weight)}</b> : <span className="dim">·</span>}</td>
                  <td><Sparkline values={row.spark} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</Loadable>
        {monitor.data ? (
          <p className="note">
            Cartera simulada de {monitor.data.model.strategy ?? "—"}, decisión del {day(monitor.data.model.decision_date)}, corrida con datos al {day(monitor.data.model.as_of)}. No es una recomendación.
          </p>
        ) : null}
      </Panel>

      <div className="stack">
        <Panel title={`Atención${monitor.data ? ` (${monitor.data.attention.length})` : ""}`}>
          <Loadable state={monitor}>{(data) => data.attention.length ? (
            <ul className="attention">
              {data.attention.map((item) => (
                <li key={`${item.code}-${item.symbol ?? ""}`} className={item.severity}>
                  <span>{item.message}</span>
                  {item.job ? (
                    <button disabled={busy || !activity?.jobs_enabled} onClick={() => onRun(item.job!)}
                      title={activity?.jobs_disabled_reason ?? undefined}>
                      {jobLabel(item.job)}
                    </button>
                  ) : item.symbol ? <button onClick={() => onOpen(item.symbol!)}>Abrir</button> : null}
                </li>
              ))}
            </ul>
          ) : <div className="empty">Nada pendiente: datos al día y último ciclo sin bloqueos.</div>}</Loadable>
        </Panel>

        <Panel title="Automatización">
          {activity ? (
            <table className="data">
              <thead><tr><th className="left">Tarea nocturna</th><th>Última</th><th>Resultado</th><th>Próxima</th></tr></thead>
              <tbody>
                {activity.scheduled.map((task) => (
                  <tr key={task.name}>
                    <td className="left">{task.name.replace(/^Atlas /, "")}</td>
                    <td>{stamp(task.last_run)}</td>
                    <td>{taskResult(task.state, task.last_result)}</td>
                    <td title={stamp(task.next_run)}>{ago(task.next_run)}</td>
                  </tr>
                ))}
                {!activity.scheduled.length ? <tr><td className="left dim" colSpan={4}>Consultando tareas programadas…</td></tr> : null}
              </tbody>
            </table>
          ) : <div className="empty">Sin conexión.</div>}
        </Panel>
      </div>
    </div>
  );
}

export function taskResult(state: string, code: number | null) {
  if (state === "Running") return <span className="warn">corriendo</span>;
  if (state === "Disabled") return <span className="down">desactivada</span>;
  if (code === 0) return <span className="up">OK</span>;
  if (code === 267011) return <span className="dim">nunca corrió</span>;
  if (code === null) return <span className="dim">—</span>;
  return <span className="down">falló ({code})</span>;
}
