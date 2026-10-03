import { useMemo } from "react";
import { atlasApi } from "../api";
import { day, num, pct, tone, usd, words } from "../format";
import { useApi } from "../hooks";
import { Loadable, Panel } from "../ui";

export function WorldScreen({ reloadKey, canRun, onRun }: { reloadKey: number; canRun: boolean; onRun: (jobId: string) => void }) {
  const world = useApi(atlasApi.latestWorld, reloadKey);
  const risks = useMemo(
    () => [...(world.data?.risk_summary ?? [])].sort((a, b) => Math.abs(b.net_pressure) - Math.abs(a.net_pressure)).slice(0, 25),
    [world.data],
  );
  const events = useMemo(() => [...(world.data?.events ?? [])].sort((a, b) => b.severity - a.severity).slice(0, 25), [world.data]);
  const flows = (world.data?.trade_flows ?? []).filter((flow) => flow.status === "available").slice(0, 20);
  const proposals = world.data?.world_agents?.proposals ?? [];

  return (
    <div className="grid two-grid">
      <Panel className="span-2" title="Corrida mundial" aside={<button disabled={!canRun} onClick={() => onRun("world")}>Actualizar inteligencia mundial</button>}>
        <Loadable state={world} empty="No hay corrida mundial. Lánzala con el botón.">{(data) => (
          <p className="headline">
            Observado el {day(data.summary.observed_at)} · {num(data.summary.counts.entities, 0)} entidades · {num(data.summary.counts.relations, 0)} relaciones · {num(data.summary.counts.events, 0)} eventos · {num(data.summary.counts.exposures, 0)} exposiciones · fuentes: {data.summary.providers.map(words).join(", ")}
            {data.summary.blocking_checks_passed ? "" : " · AUDITORÍA SIN APROBAR"}
          </p>
        )}</Loadable>
      </Panel>

      <Panel title="Presión por entidad" aside={<span className="dim">índice de exposición transmitida, no probabilidad</span>}>
        <Loadable state={world}>{() => (
          <table className="data">
            <thead><tr><th className="left">Entidad</th><th className="left">Tipo</th><th>Eventos</th><th>Adversa</th><th>Favorable</th><th>Neta</th></tr></thead>
            <tbody>
              {risks.map((risk) => (
                <tr key={risk.entity_id}>
                  <td className="left"><b>{risk.entity_name}</b></td><td className="left dim">{words(risk.entity_type)}</td>
                  <td>{risk.event_count}</td><td>{num(risk.adverse_exposure, 3)}</td><td>{num(risk.opportunity_exposure, 3)}</td>
                  <td className={tone(-risk.net_pressure)}>{num(risk.net_pressure, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</Loadable>
      </Panel>

      <Panel title="Eventos más severos">
        <Loadable state={world}>{() => (
          <table className="data">
            <thead><tr><th>Fecha</th><th>Sev.</th><th>Tono</th><th className="left">Evento</th></tr></thead>
            <tbody>
              {events.map((event) => (
                <tr key={event.event_id}>
                  <td>{day(event.event_time)}</td><td>{num(event.severity, 2)}</td>
                  <td className={tone(event.tone)}>{num(event.tone, 1)}</td>
                  <td className="left wrap">
                    {event.source_url ? <a href={event.source_url} target="_blank" rel="noreferrer">{event.title} ↗</a> : event.title}
                    <span className="dim"> · {words(event.event_type)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</Loadable>
      </Panel>

      <Panel title="Dependencias comerciales" aside={<span className="dim">UN Comtrade</span>}>
        <Loadable state={world}>{() => flows.length ? (
          <table className="data">
            <thead><tr><th className="left">Ruta</th><th className="left">Producto</th><th>Periodo</th><th>Valor</th><th>Cuota</th></tr></thead>
            <tbody>
              {flows.map((flow) => (
                <tr key={`${flow.reporter_iso3}-${flow.partner_iso3}-${flow.commodity_code}`}>
                  <td className="left"><b>{flow.reporter_iso3}</b> ← {flow.partner_iso3}</td>
                  <td className="left wrap">{flow.commodity_name} <span className="dim">HS {flow.commodity_code}</span></td>
                  <td>{flow.period}</td><td>{usd(flow.bilateral_value_usd)}</td><td>{pct(flow.bilateral_share)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">La fuente no devolvió flujos para este corte.</div>}</Loadable>
      </Panel>

      <Panel title={`Propuestas de los agentes (${proposals.length})`} aside={<span className="dim">borradores sin revisar</span>}>
        {proposals.length ? (
          <ul className="hits">
            {proposals.map((proposal) => (
              <li key={proposal.proposal_id}>
                <span className="dim">{proposal.agent_name} · {proposal.evidence_ids.length} evidencias · modelo {words(proposal.model_status)}</span>
                <p>{proposal.overview}</p>
              </li>
            ))}
          </ul>
        ) : <div className="empty">Sin propuestas en esta corrida.</div>}
      </Panel>
    </div>
  );
}
