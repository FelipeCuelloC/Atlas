import { useState } from "react";
import { day, isNumber, num, tone } from "../format";
import type { ApiState } from "../hooks";
import { DIRECTION_TEXT, eventKind } from "../tesLogic";
import type { TesSnapshot } from "../tesTypes";
import { Loadable, Panel } from "../ui";

export function EventsScreen({ analytics }: { analytics: ApiState<TesSnapshot> }) {
  const [direction, setDirection] = useState("all");
  return <div className="stack">
    <Panel title="Próximos eventos oficiales">
      <Loadable state={analytics}>{(snapshot) => snapshot.events.upcoming.length ? (
        <table className="data tes-table">
          <thead><tr><th className="text">Fecha</th><th className="text">Tipo</th><th className="text">Evento</th><th className="text">Estado</th><th className="text">Fuente</th></tr></thead>
          <tbody>{snapshot.events.upcoming.map((event) => (
            <tr key={`${event.date}:${event.kind}:${event.label}`}>
              <td className="text mono">{day(event.date)}</td><td className="text">{eventKind(event.kind)}</td><td className="text">{event.label}</td>
              <td className="text">{event.status ? event.status.replaceAll("_", " ") : "—"}</td><td className="text">{event.source_id ?? "—"}</td>
            </tr>
          ))}</tbody>
        </table>
      ) : <div className="empty">Sin eventos próximos en el calendario cargado. No se suponen fechas por recurrencia.</div>}</Loadable>
    </Panel>
    <Panel title="Reacción de la curva a cambios de tasa del Banco de la República" aside={
      <label>Tipo de cambio <select value={direction} onChange={(event) => setDirection(event.target.value)}>
        {Object.entries(DIRECTION_TEXT).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select></label>}>
      <Loadable state={analytics}>{(snapshot) => {
        const study = snapshot.events.banrep_changes;
        const windows = (study?.windows ?? []).filter((row) => (row.direction ?? "all") === direction);
        if (!study) return <div className="empty">Sin estudio de eventos en este corte.</div>;
        return <>
          {windows.length ? (
            <table className="data tes-table">
              <thead><tr><th className="num">Ventana (días háb.)</th><th className="text">Serie</th><th className="text">Dirección</th><th className="num">Media (pb)</th><th className="num">t</th><th className="num">n</th></tr></thead>
              <tbody>{windows.map((row) => (
                <tr key={`${row.window_days}:${row.series}:${row.direction}`}>
                  <td className="num">{row.window_days}</td><td className="text">{row.series}</td><td className="text">{DIRECTION_TEXT[row.direction ?? "all"] ?? row.direction}</td>
                  <td className="num"><span className={tone(row.mean_bp)}>{isNumber(row.mean_bp) ? `${row.mean_bp > 0 ? "+" : ""}${num(row.mean_bp, 1)}` : "—"}</span></td>
                  <td className="num">{num(row.t_stat, 2)}</td><td className="num">{row.n}</td>
                </tr>
              ))}</tbody>
            </table>
          ) : <div className="empty">Sin ventanas para esa dirección.</div>}
          <p className="note">
            Muestra: {study.n} cambios de tasa{isNumber(study.n_hikes) ? ` (${study.n_hikes} alzas, ${study.n_cuts ?? "—"} recortes)` : ""}, de {day(study.first_change)} a {day(study.last_change)}.
            Los n por ventana son menores: se excluyen fechas sin dato. {study.note ?? ""}
            {snapshot.flags.includes("event_study_changes_only_effective_dates") ? " Solo fechas efectivas de cambio; no incluye reuniones sin cambio ni mide el anuncio previo." : ""}
            {" "}Una media con |t| bajo no se distingue de cero; correlación no implica causalidad.
          </p>
        </>;
      }}</Loadable>
    </Panel>
  </div>;
}
