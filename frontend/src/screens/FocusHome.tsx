import type { ProjectFocus } from "../projectFocus";
import { atlasApi } from "../api";
import { useApi } from "../hooks";
import { Loadable, Panel } from "../ui";

const names: Record<string, string> = {
  tes_cop_1y: "TES cero cupón COP · 1 año",
  tes_cop_5y: "TES cero cupón COP · 5 años",
  tes_cop_10y: "TES cero cupón COP · 10 años",
  policy_rate: "Tasa de política",
  ipc_monthly: "IPC · variación mensual",
  ipc_annual: "IPC · variación anual",
  ipc_index: "IPC · índice total",
};

function stamp(value: string | null): string {
  return value ? new Date(value).toLocaleString("es-CO", {timeZone: "America/Bogota"}) : "Sin consulta";
}

export function FocusHome({ focus }: {focus: ProjectFocus}) {
  const state = useApi((signal) => atlasApi.fixedIncome(signal), "fixed-income", 30000);
  return <div className="stack">
    <Panel title="Monitor semanal de renta fija colombiana" aside={<span>Hito 1 · datos</span>}>
      <p>Curva TES, tasa de política e inflación, con fuente y fecha del dato. Cobertura incompleta: los vacíos se muestran abajo.</p>
      <p className="note">Todavía no hay monitor semanal publicado ni pronósticos TES. El monitor y la imagen para LinkedIn corresponden al Hito 2.</p>
      {state.error ? <p className="error">No se pudo actualizar la consulta: {state.error}. Los valores previos, si aparecen, corresponden a la última consulta exitosa.</p> : null}
      <Loadable state={state}>{data => <>
        <p>{data.observations.toLocaleString("es-CO")} observaciones · {data.batches} archivos/versiones · corte de consulta {data.as_of}</p>
        <p className="note">Curva cero cupón estimada por Banrep, con operaciones SEN/MEC como insumo. No equivale al cierre negociado de un bono. Tasas en puntos porcentuales.</p>
        <div className="table-wrap"><table className="data fixed-income-table"><thead><tr>
          <th>Serie</th><th>Último valor</th><th>Fecha del dato</th><th>Cobertura</th><th>Calidad</th>
        </tr></thead><tbody>{data.series.map(row => <tr key={row.series}>
          <td>{row.last_provenance ? <a href={row.last_provenance.source_url} target="_blank" rel="noreferrer">{names[row.series] ?? row.series} ↗</a> : names[row.series] ?? row.series}</td>
          <td>{row.last_value === null ? "Pendiente" : `${row.last_value.toLocaleString("es-CO", {maximumFractionDigits: 2})}${row.unit === "percent" ? " %" : ""}`}</td>
          <td>{row.last_date ?? "Sin datos"}{row.age_days !== null ? <div className="note">Hace {row.age_days} días</div> : null}</td>
          <td>{row.count ? `${row.first_date} → ${row.last_date}` : "Sin carga"}<div className="note">{row.count.toLocaleString("es-CO")} observaciones</div></td>
          <td>{row.freshness === "age_alert" ? <span className="warn">Revisar atraso</span> : row.freshness === "empty" ? "Pendiente" : row.freshness === "publication_calendar_unverified" ? "Fecha de publicación pendiente" : row.freshness === "next_release_scheduled" ? "Próxima publicación registrada" : "Observación reciente"}
            {row.continuity.status === "calendar_unverified" ? <div className="note">Calendario no verificado · {row.continuity.missing_count} ausencias candidatas</div> : row.continuity.missing_count > 0 ? <div className="warn">{row.continuity.missing_count} periodos sin datos en el rango</div> : null}
          </td>
        </tr>)}</tbody></table></div>
        <p className="note">Una consulta reciente no vuelve reciente el dato. No se rellenan ausencias. La cobertura histórica descargada hoy no constituye evidencia prospectiva.</p>
        <p className="note">{data.disclaimer}</p>
      </>}</Loadable>
    </Panel>
    <Panel title="Próximos eventos oficiales">
      <Loadable state={state}>{data => <>
        {data.events.length ? <div className="table-wrap"><table className="data fixed-income-table"><thead><tr><th>Fecha Bogotá</th><th>Evento</th><th>Procedencia</th></tr></thead><tbody>{data.events.slice(0, 8).map(event => <tr key={event.event_id}>
          <td>{event.event_date}{event.event_time ? ` · ${event.event_time}` : " · hora no confirmada"}</td>
          <td><a href={event.event_url} target="_blank" rel="noreferrer">{event.title} ↗</a><div className="note">{event.status === "not_in_latest_calendar" ? "Ya no figura en el calendario vigente; confirmar" : "Programado; puede cambiar"}</div></td>
          <td><a href={event.source_url} target="_blank" rel="noreferrer">Calendario oficial ↗</a><div className="note">Conocido desde {stamp(event.first_seen)}</div></td>
        </tr>)}</tbody></table></div> : <p className="note">Sin calendario cargado. No se suponen fechas por recurrencia.</p>}
        <ul>{data.gaps.map(gap => <li key={gap}>{gap}</li>)}</ul>
      </>}</Loadable>
    </Panel>
    <Panel title="Fuentes y última consulta">
      <p className="note">Permisos revisados para uso local. La publicación requiere comprobar el uso concreto. Fuente: Departamento Administrativo Nacional de Estadística: www.dane.gov.co.</p>
      <Loadable state={state}>{data => <div className="table-wrap"><table className="data fixed-income-table"><thead><tr><th>Fuente</th><th>Estado</th><th>Consulta Bogotá</th></tr></thead><tbody>{data.sources.map(source => <tr key={source.source_id}>
        <td><a href={source.url} target="_blank" rel="noreferrer">{source.label} ↗</a><div className="note">{source.origin} · <a href={source.terms_url} target="_blank" rel="noreferrer">Condiciones de uso ↗</a></div></td>
        <td>{source.status === "restricted" ? "Bloqueada: permiso pendiente" : source.status === "not_found" ? "Información vigente sin confirmar" : "Fuente revisada"}
          {source.last_error ? <div className="error">{source.last_error}</div> : source.last_attempt_status === "not_attempted" ? <div className="note">Sin corrida de descarga/importación</div> : null}</td>
        <td>{stamp(source.last_consulted_at)}{source.last_data_date ? <div className="note">Último dato: {source.last_data_date}</div> : null}</td>
      </tr>)}</tbody></table></div>}</Loadable>
    </Panel>
    <Panel title="Evidencia antes que funciones">
      <ol><li>Hito 0: cerrar Biblioteca, congelar módulos y fijar el alcance.</li><li>Hito 1: fuentes oficiales, procedencia y calidad de datos.</li><li>Hito 2: registro de pronósticos, Brier y monitor privado.</li><li>Hito 3: archivo público y primer monitor con tres pronósticos.</li><li>Semanas 5–8: operación semanal y decisión basada en evidencia.</li></ol>
      <p><a href="#/postmaker">Preparar publicación para LinkedIn ↗</a> · <a href="#/library">Biblioteca académica ↗</a></p>
    </Panel>
    <Panel title="Alcance congelado">
      <p>Empresa, Laboratorio, Mundo, Economic Brain y red causal permanecen congelados. Su código y su historial se conservan.</p>
      <p>Inicio: {focus.started_on} · revisión: {focus.review_on}. No hay desbloqueo automático.</p>
      <p className="note">Quant y Fase 4 son historial heredado; no acreditan resultados del futuro monitor TES.</p>
    </Panel>
  </div>;
}
