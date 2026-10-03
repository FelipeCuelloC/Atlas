import { atlasApi } from "../api";
import { day, num, pct, usd, words } from "../format";
import { useApi } from "../hooks";
import { Facts, Flag, Loadable, Panel } from "../ui";

const REQUIREMENTS: Record<string, string> = {
  mature_paper_forecasts: "Pronósticos paper maduros",
  complete_forward_evaluations: "Evaluaciones prospectivas completas",
  observation_span_calendar_days: "Días calendario observados",
  independent_reconciliation: "Reconciliación independiente",
  operational_controls: "Límites operativos",
  session_continuity: "Continuidad de sesiones",
  operator_roles_ready: "Identidades dueño y riesgo",
};
const STATUS: Record<string, string> = {
  collecting_evidence: "Acumulando evidencia",
  awaiting_human_approvals: "Esperando aprobaciones humanas",
  review_ready_execution_disabled: "Lista para revisión · ejecución apagada",
};

function show(value: number | boolean | null): string {
  if (typeof value === "boolean") return value ? "sí" : "no";
  return value === null ? "—" : String(value);
}

export function Phase4Screen({ reloadKey, canRun, onRun }: { reloadKey: number; canRun: boolean; onRun: (jobId: string) => void }) {
  const latest = useApi(atlasApi.latestPhase4, reloadKey);
  const status = useApi(atlasApi.phase4Status, reloadKey);

  return (
    <div className="grid two-grid">
      <Panel title="Compuerta de promoción" aside={<button disabled={!canRun} onClick={() => onRun("phase4")}>Correr ciclo Fase 4</button>}>
        <Loadable state={latest}>{(data) => (
          <>
            <p className="headline">
              {STATUS[data.summary.status] ?? words(data.summary.status)} · ciclo del {day(data.summary.as_of)}
            </p>
            <table className="data">
              <thead><tr><th className="left">Requisito</th><th>Actual</th><th>Requerido</th><th>Estado</th></tr></thead>
              <tbody>
                {data.requirements.map((requirement) => (
                  <tr key={requirement.id}>
                    <td className="left">{REQUIREMENTS[requirement.id] ?? words(requirement.id)}</td>
                    <td>{show(requirement.actual)}</td><td>{show(requirement.required)}</td>
                    <td><Flag ok={requirement.passed} yes="cumple" no="falta" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Facts rows={[
              ["Sesiones elegibles por pronóstico", `${data.paper_sessions.prospective_eligible_sessions} de ${data.paper_sessions.minimum_mature_sessions}`],
              ["Captura de sesiones", `${pct(data.session_continuity.capture_rate, 0)} · ${data.session_continuity.missing_sessions} perdidas`],
              ["Reconciliación", <><Flag ok={data.reconciliation.blocking_checks_passed} yes="aprobada" no="bloqueada" /> · {data.reconciliation.discrepancies} discrepancias</>],
              ["Límites duros", <><Flag ok={data.controls.hard_limits_passed} yes="dentro" no="excedidos" /> · {data.controls.breaches} excesos</>],
              ["Cuentas paper activas", `${data.controls.active_accounts} · ${usd(data.controls.aggregate_notional_usd)} nocional`],
              ["Interruptor de emergencia", data.controls.paper_kill_switch_engaged ? <span className="down">ACTIVADO</span> : "disponible"],
              ["Identidades", <Flag ok={data.operator_identity.roles_ready_for_pilot_review} yes="dueño y riesgo inscritos" no="falta inscribir riesgo" />],
              ["Aprobaciones humanas", <Flag ok={data.promotion.approvals_complete} yes="completas" no="pendientes" />],
              ["Órdenes enviadas", String(data.orders_sent)],
            ]} />
          </>
        )}</Loadable>
        <p className="note">Inscribir roles, aprobar y poner en cuarentena se hace por consola con tu identidad de Windows; no hay botón para eso a propósito.</p>
      </Panel>

      <div className="stack">
        <Panel title="Diagnóstico actual">
          <Loadable state={status}>{(data) => (
            <>
              <Facts rows={[
                ["Corte", day(data.as_of)],
                ["Capturas válidas", num(data.continuity.captured_eligible_sessions, 0)],
                ["Sesiones faltantes", <span className={(data.continuity.missing_sessions ?? 0) > 0 ? "down" : ""}>{num(data.continuity.missing_sessions, 0)}</span>],
                ["Pronósticos maduros", `${data.maturity.mature_forecasts} de 3`],
                ["Evaluaciones completas", String(data.maturity.complete_forward_evaluations)],
                ["Días observados", String(data.maturity.observation_span_calendar_days)],
                ["Pronósticos en cuarentena", String(data.quarantined_forecasts?.length ?? 0)],
                ["Cuentas cerradas", `${data.closed_accounts?.length ?? 0} (${data.closed_accounts?.filter((account) => account.counts_toward_gate).length ?? 0} cuentan para la compuerta)`],
                ["Cadenas verificadas", `${Object.values(data.ledgers).filter((ledger) => ledger.chain_verified).length} de ${Object.keys(data.ledgers).length}`],
                ["Límites entre configuraciones", data.limit_coherence ? <Flag ok={data.limit_coherence.status === "coherent"} yes="coherentes" no={data.limit_coherence.violations.join("; ")} /> : "—"],
              ]} />
              {data.actions.length ? (
                <ul className="attention">{data.actions.map((action) => <li key={action.code} className="warning"><span>{action.message}</span></li>)}</ul>
              ) : null}
            </>
          )}</Loadable>
        </Panel>

        <Panel title="Precios de las posiciones paper" aside={status.data ? <span className="dim">sesión requerida {day(status.data.market.required_market_date)}</span> : null}>
          <Loadable state={status}>{(data) => data.market.positions.length ? (
            <table className="data">
              <thead><tr><th className="left">Activo</th><th>Último precio</th><th className="left">Fechas sin retorno</th></tr></thead>
              <tbody>
                {data.market.positions.map((position) => (
                  <tr key={position.symbol}>
                    <td className="left"><b>{position.symbol}</b></td><td>{day(position.latest_date)}</td>
                    <td className={`left ${position.missing_return_dates.length ? "down" : "dim"}`}>
                      {position.missing_return_dates.length ? position.missing_return_dates.map(day).join(", ") : "completo"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="empty">No hay cuentas paper abiertas. Se abre una con el próximo pronóstico sellado.</div>}</Loadable>
        </Panel>

        <Panel title="Sesiones elegibles por pronóstico">
          <Loadable state={status}>{(data) => Object.keys(data.maturity.eligible_by_forecast).length ? (
            <table className="data">
              <thead><tr><th className="left">Pronóstico</th><th>Sesiones</th><th>Faltan</th></tr></thead>
              <tbody>
                {Object.entries(data.maturity.eligible_by_forecast).map(([forecast, sessions]) => (
                  <tr key={forecast}>
                    <td className="left mono">{forecast.slice(0, 28)}</td><td>{sessions}</td>
                    <td>{Math.max(0, data.maturity.minimum_sessions_per_forecast - sessions)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="empty">Ningún pronóstico vigente acumula sesiones todavía.</div>}</Loadable>
        </Panel>
      </div>
    </div>
  );
}
