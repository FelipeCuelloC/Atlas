import { atlasApi } from "../api";
import { MetricsTable } from "../components/TesParts";
import { day, num, stamp } from "../format";
import { useApi } from "../hooks";
import type { ApiState } from "../hooks";
import { attentionItems, eventKind } from "../tesLogic";
import type { TesSnapshot, TesSummary } from "../tesTypes";
import { Loadable, Panel } from "../ui";

const FRESHNESS: Record<string, string> = {
  age_alert: "Revisar atraso", empty: "Pendiente", publication_calendar_unverified: "Calendario sin verificar",
  next_release_scheduled: "Próxima publicación registrada",
};

/** Monitor TES: métricas, atención, próximos eventos y cobertura de fuentes. */
export function FocusHome({ summary, analytics, canRun, onRun }: {
  summary: ApiState<TesSummary>;
  analytics: ApiState<TesSnapshot>;
  canRun: boolean;
  onRun: (jobId: string) => void;
}) {
  const integrity = useApi((signal) => atlasApi.fixedIncome(signal), "fixed-income", 30000);
  const snapshot = analytics.data;
  const attention = [
    ...(summary.error && !summary.data ? [{ key: "summary", level: "critical" as const, text: `Sin resumen TES: ${summary.error}` }] : []),
    ...attentionItems(summary.data, snapshot, integrity.data),
    ...(integrity.error && !integrity.data ? [{ key: "integrity", level: "warning" as const, text: `Sin estado de integridad: ${integrity.error}` }] : []),
  ];
  return <div className="stack">
    <Panel title="Métricas" aside={snapshot ? <span className="mono">datos al {day(snapshot.as_of)} · build {snapshot.build_id.slice(0, 8)}</span> : null}>
      <Loadable state={analytics}>{(data) => <>
        <MetricsTable metrics={data.metrics} />
        <p className="note">Δ en puntos básicos. Percentiles sobre la historia disponible de cada métrica (n = observaciones). Tasas en % efectivo anual; «modelo» depende de interpolación o supuestos.</p>
      </>}</Loadable>
    </Panel>

    <div className="grid two-grid">
      <Panel title="Atención" aside={<span className="mono">{attention.length}</span>}>
        {attention.length ? <ul className="attention">{attention.map((item) => (
          <li key={item.key} className={item.level}>
            <div><span>{item.text}</span>{item.hint ? <span className="dim">{item.hint}</span> : null}</div>
            {item.job ? <button disabled={!canRun} title={canRun ? undefined : "Otro trabajo está en curso o los trabajos están deshabilitados"} onClick={() => onRun(item.job!.id)}>{item.job.label}</button> : null}
          </li>
        ))}</ul> : <div className="empty">Nada pendiente: datos al día, convenciones verificadas y publicación revisada.</div>}
        {snapshot && snapshot.flags.length ? <p className="note">Avisos del análisis: {snapshot.flags.map((flag) => flag.replaceAll("_", " ")).join(" · ")}</p> : null}
      </Panel>

      <Panel title="Próximos eventos" aside={<a href="#/eventos">todos</a>}>
        <Loadable state={analytics}>{(data) => data.events.upcoming.length ? (
          <table className="data tes-table"><thead><tr><th className="text">Fecha</th><th className="text">Evento</th></tr></thead>
            <tbody>{data.events.upcoming.slice(0, 6).map((event) => (
              <tr key={`${event.date}:${event.kind}`}><td className="text mono">{day(event.date)}</td><td className="text">{eventKind(event.kind)} · {event.label}</td></tr>
            ))}</tbody></table>
        ) : <div className="empty">Sin eventos próximos en el calendario cargado.</div>}</Loadable>
      </Panel>
    </div>

    <Panel title="Fuentes y cobertura" aside={integrity.data ? <span className="mono">{integrity.data.observations.toLocaleString("es-CO")} obs. · {integrity.data.batches} archivos</span> : null}>
      <Loadable state={integrity}>{(data) => <>
        <table className="data tes-table"><thead><tr>
          <th className="text">Serie</th><th className="num">Último</th><th className="num">Fecha</th><th className="num">Obs.</th><th className="text">Estado</th>
        </tr></thead><tbody>{data.series.map((row) => (
          <tr key={row.series}>
            <td className="text">{row.last_provenance ? <a href={row.last_provenance.source_url} target="_blank" rel="noreferrer">{row.series} ↗</a> : row.series}</td>
            <td className="num">{row.last_value === null ? "—" : `${num(row.last_value, 2)}${row.unit === "percent" ? " %" : ""}`}</td>
            <td className="num">{day(row.last_date)}</td>
            <td className="num">{row.count.toLocaleString("es-CO")}</td>
            <td className="text">{FRESHNESS[row.freshness] ?? "Reciente"}{row.continuity.missing_count > 0 && row.continuity.status !== "calendar_unverified" ? ` · ${row.continuity.missing_count} vacíos` : ""}</td>
          </tr>
        ))}</tbody></table>
        <table className="data tes-table"><thead><tr><th className="text">Fuente</th><th className="text">Estado</th><th className="num">Consulta</th><th className="num">Último dato</th></tr></thead>
          <tbody>{data.sources.map((source) => (
            <tr key={source.source_id}>
              <td className="text"><a href={source.url} target="_blank" rel="noreferrer">{source.label} ↗</a> · <a href={source.terms_url} target="_blank" rel="noreferrer">condiciones</a></td>
              <td className="text">{source.last_error ? <span className="down">{source.last_error}</span> : source.status === "restricted" ? "Bloqueada: permiso pendiente" : source.status === "not_found" ? "Vigencia sin confirmar" : "Revisada"}</td>
              <td className="num">{stamp(source.last_consulted_at)}</td><td className="num">{day(source.last_data_date)}</td>
            </tr>
          ))}</tbody></table>
      </>}</Loadable>
    </Panel>
  </div>;
}
