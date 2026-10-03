import { atlasApi } from "../api";
import { ago, day, isNumber, num, pct, stamp, tone, words } from "../format";
import { useApi } from "../hooks";
import type { LabDiversification, LabPortfolio, LabStatus } from "../types";
import { Facts, Loadable, Panel } from "../ui";

const ATTACKS: Record<string, string> = {
  subperiods: "¿Funciona en cada bloque de 5 años?",
  benchmark_alpha: "¿Le gana a repartir igual entre las 10?",
  recent_decay: "¿Sigue funcionando en los últimos 3 años?",
};
const FAMILIES: Record<string, string> = { refute: "refutar", risk: "riesgo", signal_ic: "señal", portfolio: "cartera" };

export function labStateText(lab: LabStatus): { text: string; working: boolean } {
  switch (lab.state) {
    case "running":
      return { text: `investigando: ${lab.current?.name ?? "…"} · faltan ${lab.pending ?? "?"} de ${lab.space ?? "?"}`, working: true };
    case "idle": return { text: `laboratorio al día (${lab.space ?? 0} experimentos con datos al ${day(lab.data_end)})`, working: false };
    case "paused_battery": return { text: "laboratorio en pausa: equipo en batería", working: false };
    case "waiting_job": return { text: "laboratorio esperando al trabajo en curso", working: false };
    case "budget_spent": return { text: "laboratorio: presupuesto diario agotado", working: false };
    case "error": return { text: `laboratorio con error: ${lab.detail ?? ""}`, working: false };
    case "stalled": return { text: "laboratorio sin señal hace más de 3 minutos", working: false };
    default: return { text: "laboratorio detenido", working: false };
  }
}

function verdict(value: unknown, yes: string, no: string) {
  return value ? <span className="down">{yes}</span> : <span className="up">{no}</span>;
}

function DiversificationRows({ label, data }: { label: string; data: LabDiversification }) {
  return (
    <tr>
      <td className="left">{label}</td>
      <td>{num(data.assets, 0)}</td>
      <td>{num(data.effective_assets, 1)}</td>
      <td>{pct(data.average_volatility, 0)}</td>
      <td>{num(data.average_correlation, 2)}</td>
      <td><b>{pct(data.portfolio_volatility, 1)}</b></td>
      <td title="Volatilidad media × raíz de la correlación media: lo que no se diversifica">{pct(data.systematic_floor, 1)}</td>
      <td>{pct(data.portfolio_volatility - data.systematic_floor, 1)}</td>
    </tr>
  );
}

function PortfolioTable({ rows }: { rows: LabPortfolio[] }) {
  return (
    <table className="data">
      <thead><tr>
        <th className="left">Cartera (señal · tamaño · pesos · rebalanceo · universo)</th>
        <th>Sharpe</th><th title="Sharpe de repartir igual en todo el universo">Índice</th>
        <th title="Retorno anual que el índice no explica">Alfa</th><th title="Estadístico t del alfa con errores Newey-West">t alfa</th>
        <th title="Alfa con 25 pb de costo por rotación">Alfa @25pb</th>
        <th title="Fracción de bloques de tiempo en que supera al índice">Gana</th>
        <th title="Probabilidad de que la ventaja no sea azar, dado cuántas carteras se probaron">Deflactado</th>
        <th className="left">Veredicto</th>
      </tr></thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.name}>
            <td className="left">{row.name}</td>
            <td>{num(row.sharpe)}</td><td>{num(row.benchmark_sharpe)}</td>
            <td className={tone(row.alpha_annual)}>{pct(row.alpha_annual, 1, true)}</td>
            <td>{num(row.alpha_t_stat)}</td>
            <td className={tone(row.stress_alpha_annual)}>{pct(row.stress_alpha_annual, 1, true)}</td>
            <td>{pct(row.block_win_fraction, 0)}</td>
            <td className={row.deflated_probability >= 0.95 ? "up" : "warn"}>{pct(row.deflated_probability, 0)}</td>
            <td className="left wrap">{row.status === "rejected" ? <span className="dim">{row.reasons.join("; ")}</span> : <span className="up">propuesta para tu revisión</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function LabScreen({ lab, reloadKey }: { lab: LabStatus | null; reloadKey: number }) {
  const live = lab?.state === "running";
  const findings = useApi(atlasApi.labFindings, reloadKey, live ? 8000 : 60000);
  const trials = useApi(atlasApi.labTrials, reloadKey, live ? 4000 : 60000);
  const state = lab ? labStateText(lab) : null;

  return (
    <div className="grid two-grid">
      <Panel className="span-2" title="Laboratorio" aside={state ? <span className={state.working ? "warn" : "dim"}>{state.text}</span> : null}>
        <Loadable state={findings}>{(data) => (
          <Facts rows={[
            ["Experimentos distintos intentados", `${data.counts.distinct_experiments} (${data.counts.failed} fallidos)`],
            ["Datos usados", `hasta ${day(data.data_end)}`],
            ["Ataques a las estrategias actuales", `${data.counts.refuted} de ${data.counts.refutation_attempts} las refutan`],
            ["Carteras probadas", String(data.counts.portfolio_trials)],
            ["Ventaja que da el azar con esas pruebas", `Sharpe ${num(data.luck_sharpe_annual)} sobre el índice`],
            ["Propuestas que pasan la barrera", data.counts.proposals ? <b className="up">{data.counts.proposals}</b> : "ninguna"],
          ]} />
        )}</Loadable>
        <p className="note">
          Corre solo mientras Atlas está abierto y el equipo enchufado. Cada intento queda en un ledger encadenado; el laboratorio no cambia la barrera ni la configuración, y lo máximo que produce es una propuesta para que la revises.
        </p>
      </Panel>

      <Panel className="span-2" title="¿Se sostienen las estrategias que Atlas ya usa?">
        <Loadable state={findings}>{(data) => data.refutations.length ? (
          <table className="data">
            <thead><tr><th className="left">Estrategia</th><th className="left">Ataque</th><th className="left">Resultado</th><th className="left">Veredicto</th></tr></thead>
            <tbody>
              {data.refutations.map((row) => (
                <tr key={row.name}>
                  <td className="left">{words(row.strategy_id)}</td>
                  <td className="left wrap">{ATTACKS[row.attack] ?? row.attack}</td>
                  <td className="left">
                    {row.attack === "subperiods" ? `Sharpe por bloque: ${(row.block_sharpes as number[]).map((value) => num(value)).join(" · ")}` : null}
                    {row.attack === "benchmark_alpha" ? `alfa ${pct(row.alpha_annual, 1, true)} (t ${num(row.alpha_t_stat)}) · gana en ${pct(row.block_win_fraction, 0)} de los bloques` : null}
                    {row.attack === "recent_decay" ? `Sharpe reciente ${num(row.recent_sharpe)} vs anterior ${num(row.earlier_sharpe)}` : null}
                  </td>
                  <td className="left">{verdict(row.refuted, "no se sostiene", "resiste")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">Aún sin ataques. Requiere una corrida quant.</div>}</Loadable>
      </Panel>

      <Panel className="span-2" title="Carteras candidatas" aside={<span className="dim">mejores 40 por t del alfa · costos de 5 pb incluidos</span>}>
        <Loadable state={findings}>{(data) => data.portfolios.length ? <PortfolioTable rows={data.portfolios} /> : <div className="empty">Todavía no se ha probado ninguna cartera.</div>}</Loadable>
      </Panel>

      <Panel title="Señales: ¿ordenan el retorno siguiente?" aside={<span className="dim">IC de rangos · |t| mayor primero</span>}>
        <Loadable state={findings}>{(data) => (
          <table className="data">
            <thead><tr><th className="left">Señal</th><th>Horizonte</th><th className="left">Universo</th><th>IC medio</th><th>t</th><th title="Tercio superior menos tercio inferior, anualizado">Diferencial</th><th title="IC en la primera y en la segunda mitad de la historia">Mitades</th></tr></thead>
            <tbody>
              {data.signals.slice(0, 30).map((row) => (
                <tr key={row.name}>
                  <td className="left">{words(row.signal)}</td><td>{row.horizon} ses.</td>
                  <td className="left dim">{row.universe === "watchlist" ? "10" : "todo"}</td>
                  <td className={tone(row.mean_ic)}>{num(row.mean_ic, 3)}</td>
                  <td className={Math.abs((row.ic_t_stat as number) ?? 0) >= 2 ? "" : "dim"}>{num(row.ic_t_stat)}</td>
                  <td className={tone(row.spread_annualized)}>{pct(row.spread_annualized, 1, true)}</td>
                  <td className="dim">{num(row.mean_ic_first_half, 3)} / {num(row.mean_ic_second_half, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</Loadable>
        <p className="note">Un IC negativo significa que la señal ordena al revés: lo que puntúa alto rinde menos después.</p>
      </Panel>

      <div className="stack">
        <Panel title="Diversificación" aside={<span className="dim">últimas 252 sesiones</span>}>
          <Loadable state={findings}>{(data) => data.risk.diversification ? (
            <table className="data">
              <thead><tr><th className="left">Cartera</th><th>N</th><th>N efectivo</th><th>Vol media</th><th>Corr. media</th><th>Vol cartera</th><th>Piso</th><th>Diversificable</th></tr></thead>
              <tbody>
                <DiversificationRows label="Las 10 a igual peso" data={data.risk.diversification.equal_weight} />
                {data.risk.diversification.model_portfolio ? (
                  <DiversificationRows label={`Modelo (${data.risk.diversification.model_holdings?.join(", ")})`} data={data.risk.diversification.model_portfolio} />
                ) : null}
              </tbody>
            </table>
          ) : <div className="empty">Pendiente.</div>}</Loadable>
          <p className="note">Piso = volatilidad media × √correlación media. Es el riesgo que queda aunque se añadan más acciones del mismo tipo.</p>
        </Panel>

        <Panel title="Volatilidad esperada (GARCH)">
          <Loadable state={findings}>{(data) => (
            <table className="data">
              <thead><tr><th className="left">Activo</th><th>Próxima</th><th>Largo plazo</th><th>Razón</th><th title="Sesiones para que un choque de volatilidad se reduzca a la mitad">Vida media</th><th title="Beta frente al promedio de la watchlist, 3 años">Beta</th><th title="Beta filtrada hoy frente a hace un año">Beta hoy / hace 1 año</th></tr></thead>
              <tbody>
                {data.risk.garch.map((row) => {
                  const beta = data.risk.betas.find((item) => item.symbol === row.symbol);
                  const ratio = row.volatility_ratio as number;
                  return (
                    <tr key={row.symbol}>
                      <td className="left"><b>{row.symbol}</b></td>
                      <td>{pct(row.forecast_volatility, 0)}</td><td>{pct(row.long_run_volatility, 0)}</td>
                      <td className={isNumber(ratio) && ratio > 1.15 ? "down" : isNumber(ratio) && ratio < 0.85 ? "up" : ""}>{num(ratio)}×</td>
                      <td>{num(row.half_life_sessions, 0)}</td>
                      <td>{num(beta?.beta)}</td>
                      <td>{num(beta?.kalman_beta_now)} / {num(beta?.kalman_beta_one_year_ago)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}</Loadable>
        </Panel>

        <Panel title="Pares cointegrados">
          <Loadable state={findings}>{(data) => data.risk.cointegration_scan ? (
            <>
              <table className="data">
                <thead><tr><th className="left">Par</th><th>ADF t</th><th>Razón de cobertura</th><th>Vida media</th></tr></thead>
                <tbody>
                  {data.risk.cointegration_scan.pairs.map((pair) => (
                    <tr key={pair.pair}><td className="left">{pair.pair}</td><td>{num(pair.adf_t_stat)}</td><td>{num(pair.hedge_ratio, 3)}</td><td>{num(pair.half_life_sessions, 0)} ses.</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="note">
                {data.risk.cointegration_scan.pairs_passing_5pct} de {data.risk.cointegration_scan.pairs_tested} pares pasan al 5 %; por azar se esperan {num(data.risk.cointegration_scan.expected_by_chance, 1)}. No es evidencia de una relación estable.
              </p>
            </>
          ) : <div className="empty">Pendiente.</div>}</Loadable>
        </Panel>
      </div>

      <Panel className="span-2" title={`Últimos experimentos${trials.data ? ` (${trials.data.count} en total)` : ""}`}>
        <Loadable state={trials}>{(data) => data.trials.length ? (
          <table className="data">
            <thead><tr><th>#</th><th>Cuándo</th><th className="left">Tipo</th><th className="left">Experimento</th><th>Duró</th><th className="left">Estado</th></tr></thead>
            <tbody>
              {data.trials.slice(0, 25).map((trial) => (
                <tr key={trial.sequence}>
                  <td>{trial.sequence}</td><td title={stamp(trial.recorded_at)}>{ago(trial.recorded_at)}</td>
                  <td className="left dim">{FAMILIES[trial.family] ?? trial.family}</td>
                  <td className="left">{trial.name}</td><td>{num(trial.duration_seconds, 1)} s</td>
                  <td className="left">{trial.status === "ok" ? <span className="up">ok</span> : <span className="down" title={trial.error ?? ""}>falló: {trial.error}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">El laboratorio todavía no ha corrido. Arranca solo al abrir Atlas desde su icono.</div>}</Loadable>
      </Panel>
    </div>
  );
}
