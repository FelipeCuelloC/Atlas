import { useState } from "react";
import { atlasApi } from "../api";
import { LineChart, type ChartSeries } from "../components/Charts";
import { day, num, pct, tone, usd, words } from "../format";
import { useApi } from "../hooks";
import type {
  CapacitySummaryRow,
  EquityPoint,
  ExecutionImpactSummaryRow,
  ForwardEvaluationRow,
  ResourceResponse,
  RobustnessCostRow,
  StatisticalEvidenceRow,
  StrategyComparisonRow,
} from "../types";
import { Facts, Loadable, Panel } from "../ui";

const equityPoints = (resource: ResourceResponse<EquityPoint[]> | null) =>
  (resource?.data ?? []).filter((row) => Number.isFinite(row.equity)).map((row) => ({ x: row.date, y: row.equity }));

export function QuantScreen({ reloadKey }: { reloadKey: number }) {
  const runs = useApi(atlasApi.quantRuns, reloadKey);
  const [selected, setSelected] = useState("");
  const runId = selected || runs.data?.runs[0]?.run_id || "";
  const ready = runId !== "";
  const table = <T,>(name: string) => (signal: AbortSignal) => atlasApi.quantTable<T>(runId, name, signal);
  const run = useApi((signal) => atlasApi.quantRun(runId, signal), runId, 0, ready);
  const equity = useApi(table<EquityPoint[]>("equity"), runId, 0, ready);
  const monthly = useApi(table<EquityPoint[]>("baseline-monthly"), runId, 0, ready);
  const buyHold = useApi(table<EquityPoint[]>("baseline-buy-hold"), runId, 0, ready);
  const optimized = useApi(table<EquityPoint[]>("optimized-equity"), runId, 0, ready);
  const comparison = useApi(table<StrategyComparisonRow[]>("strategy-comparison"), runId, 0, ready);
  const evidence = useApi(table<StatisticalEvidenceRow[]>("statistical-evidence"), runId, 0, ready);
  const robustness = useApi(table<RobustnessCostRow[]>("robustness-cost"), runId, 0, ready);
  const capacity = useApi(table<CapacitySummaryRow[]>("capacity-summary"), runId, 0, ready);
  const impact = useApi(table<ExecutionImpactSummaryRow[]>("execution-impact-summary"), runId, 0, ready);
  const forward = useApi(table<ForwardEvaluationRow[]>("forward-evaluations"), runId, 0, ready);
  const search = useApi((signal) => atlasApi.searchBudget(runId, signal), runId, 10000, ready);
  const reference = useApi(atlasApi.reference, reloadKey, 10000);

  if (!runs.loading && !runs.data?.runs.length) {
    return <div className="empty">{runs.error ?? "No hay corridas quant. Lanza «Correr quant» desde Trabajos."}</div>;
  }
  const summary = run.data?.summary;
  const stats = evidence.data?.data ?? [];
  const worstCost = Math.max(0, ...(robustness.data?.data ?? []).map((row) => row.transaction_cost_bps));
  const stressed = (robustness.data?.data ?? []).filter((row) => row.transaction_cost_bps === worstCost);
  const series: ChartSeries[] = [
    { name: "Factor momentum + baja vol.", color: "#ffb000", points: equityPoints(equity.data) },
    { name: "Optimización robusta", color: "#4fc3f7", points: equityPoints(optimized.data) },
    { name: "Igual peso mensual", color: "#3ddc84", points: equityPoints(monthly.data) },
    { name: "Comprar y mantener", color: "#b0b0b0", points: equityPoints(buyHold.data) },
  ];
  const positions = summary?.latest_portfolio?.positions ?? [];
  const alerts = run.data?.monitoring?.alerts ?? [];

  return (
    <div className="grid quant-grid">
      <Panel className="span-2" title="Corrida" aside={
        <select value={runId} onChange={(event) => setSelected(event.target.value)} aria-label="Corrida quant">
          {(runs.data?.runs ?? []).map((item) => <option key={item.run_id} value={item.run_id}>{day(item.as_of)} · {item.run_id}</option>)}
        </select>
      }>
        <Loadable state={run}>{() => (
          <Facts rows={[
            ["Corte / datos", `${day(summary?.as_of)} · ${day(summary?.data_start)} a ${day(summary?.data_end)}`],
            ["Universo", `${summary?.universe?.length ?? 0} activos${summary?.universe_contract?.survivorship_controlled ? "" : " · sin control de supervivencia"}`],
            ["Costo por rotación", `${num(summary?.transaction_cost_bps, 0)} pb`],
            ["Validación", `${summary?.folds ?? 0} folds walk-forward purgados · ${num(summary?.evidence?.common_oos_observations, 0)} obs. fuera de muestra`],
            ["Presupuesto histórico de esta corrida", `${summary?.evidence?.declared_total_trials ?? "—"} intentos declarados`],
            ["p histórica (solo cohorte Quant)", <span className="dim">{num(summary?.evidence?.reality_check_p_value, 3)} · excluye búsqueda del laboratorio</span>],
            ["Alertas de degradación", alerts.length ? <span className="warn">{alerts.map((alert) => words(alert.id)).join(", ")}</span> : "ninguna"],
          ]} />
        )}</Loadable>
      </Panel>

      <Panel className="span-2" title="Torneo de estrategias" aside={<span className="dim">misma ventana, mismos costos · fuera de muestra a la derecha</span>}>
        <Loadable state={comparison}>{(data) => (
          <table className="data">
            <thead><tr>
              <th className="left">Estrategia</th><th>CAGR</th><th>Sharpe</th><th>Máx. caída</th><th>Rotación</th>
              <th title="Sharpe fuera de muestra">Sharpe OOS</th><th title="Intervalo de confianza 95% por bootstrap de bloques">IC 95%</th>
              <th title="No disponible hasta reconstruir toda la familia de búsqueda comparable">Corrección de búsqueda</th>
              <th title={`Sharpe con ${worstCost} pb de costo`}>Sharpe @{worstCost}pb</th>
            </tr></thead>
            <tbody>
              {data.data.map((strategy) => {
                const oos = stats.find((row) => row.strategy_id === strategy.strategy_id);
                const stress = stressed.find((row) => row.strategy_id === strategy.strategy_id);
                return (
                  <tr key={strategy.strategy_id}>
                    <td className="left">{strategy.label}{strategy.status !== "complete" ? <span className="warn"> · {words(strategy.status)}</span> : null}</td>
                    <td className={tone(strategy.common_window_cagr)}>{pct(strategy.common_window_cagr)}</td>
                    <td>{num(strategy.common_window_sharpe)}</td>
                    <td className="down">{pct(strategy.common_window_max_drawdown)}</td>
                    <td>{num(strategy.common_window_annualized_turnover, 1)}×</td>
                    <td>{num(oos?.sharpe_zero_risk_free)}</td>
                    <td>{num(oos?.sharpe_ci_lower)} a {num(oos?.sharpe_ci_upper)}</td>
                    <td className="warn">incompleta</td>
                    <td>{num(stress?.sharpe_zero_risk_free)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}</Loadable>
        <p className="note">La cohorte se registró después de ver resultados: es evidencia retrospectiva. La prueba real es el ledger prospectivo de abajo.</p>
        <Loadable state={search}>{(budget) => <p className="note">Búsqueda actual: al menos {budget.effective_trials_lower_bound} intentos ({budget.declared_quant_trials} declarados en Quant + {budget.lab_portfolio_trials} carteras distintas en Laboratorio, incluidos fallos). {budget.reason}</p>}</Loadable>
      </Panel>

      <Panel className="span-2" title="Igual peso · comparación prospectiva">
        <Loadable state={reference}>{(data) => data.pairs.length ? <table className="data">
          <thead><tr><th>Sello</th><th>Sesiones</th><th>Faltantes</th><th>Modelo</th><th>Igual peso</th><th>Diferencia</th></tr></thead>
          <tbody>{data.pairs.slice(-8).map((pair) => <tr key={pair.pair_id}>
            <td>{day(pair.sealed_at)}</td><td>{pair.eligible_sessions}</td>
            <td className={pair.missing_sessions.length ? "down" : "dim"} title={pair.missing_sessions.join(", ")}>{pair.missing_sessions.length}</td>
            <td>{pct(pair.primary_return)}</td><td>{pct(pair.equal_return)}</td><td>{pct(pair.excess_return)}</td>
          </tr>)}</tbody>
        </table> : <div className="empty">Sin comparación sellada. Correr quant la inicia hacia adelante.</div>}</Loadable>
        <p className="note">Ambas carteras empiezan después del nuevo sello, al cierre de la primera sesión. Mismos costos de entrada y universo elegible; pesos iniciales conservados y sin rebalanceo dentro de cada comparación. Este registro no suma madurez a la compuerta de Fase 4.</p>
      </Panel>

      <p className="note span-2">Los eventos globales y sus horizontes están en <a href="#/economic-brain">Economic Brain ↗</a>.</p>

      <Panel className="span-2" title="Crecimiento de $1 (escala log)">
        <Loadable state={equity}>{() => <LineChart series={series} height={300} log formatValue={(value) => `${num(value, value < 10 ? 1 : 0)}×`} />}</Loadable>
      </Panel>

      <Panel title="Pronósticos sellados (prospectivo)">
        <Loadable state={forward}>{(data) => data.data.length ? (
          <table className="data">
            <thead><tr><th className="left">Emitido</th><th>Horizonte</th><th>Sesiones</th><th>Estado</th><th>Retorno neto</th></tr></thead>
            <tbody>
              {data.data.slice(-12).map((row) => (
                <tr key={`${row.forecast_id}-${row.horizon_sessions}`} title={row.forecast_id}>
                  <td className="left">{day(row.issued_as_of)}</td>
                  <td>{row.horizon_sessions}</td>
                  <td>{row.sessions_available}/{row.sessions_required}</td>
                  <td className={row.status === "complete" ? "up" : "dim"}>{words(row.status)}</td>
                  <td className={tone(row.realized_return ?? row.partial_realized_return)}>{pct(row.realized_return ?? row.partial_realized_return, 1, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">Ningún pronóstico sellado en esta corrida.</div>}</Loadable>
      </Panel>

      <Panel title={`Cartera simulada · decisión ${day(summary?.latest_portfolio?.decision_date)}`}>
        <table className="data">
          <thead><tr><th className="left">Activo</th><th>Peso</th><th>Puntaje</th><th>Rango</th></tr></thead>
          <tbody>
            {positions.map((position) => (
              <tr key={position.symbol}><td className="left"><b>{position.symbol}</b></td><td>{pct(position.target_weight)}</td><td>{num(position.factor_score)}</td><td>{position.score_rank ?? "—"}</td></tr>
            ))}
          </tbody>
        </table>
      </Panel>

      <Panel title="Capacidad" aside={<span className="dim">límite {pct(summary?.capacity?.participation_limit, 0)} del volumen diario</span>}>
        <Loadable state={capacity}>{(data) => (
          <table className="data">
            <thead><tr><th className="left">Estrategia</th><th>Capital</th><th>Particip. máx.</th><th>p95</th><th>Excesos</th></tr></thead>
            <tbody>
              {data.data.map((row) => (
                <tr key={`${row.strategy_id}-${row.aum_usd}`}>
                  <td className="left">{words(row.strategy_id)}</td><td>{usd(row.aum_usd)}</td>
                  <td>{pct(row.max_participation_rate, 3)}</td><td>{pct(row.p95_participation_rate, 3)}</td>
                  <td className={row.breach_rows ? "down" : ""}>{row.breach_rows}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</Loadable>
      </Panel>

      <Panel title="Costo de ejecución estimado" aside={<span className="dim">spread + impacto raíz cuadrada, sin ticks reales</span>}>
        <Loadable state={impact}>{(data) => (
          <table className="data">
            <thead><tr><th className="left">Estrategia · escenario</th><th>Capital</th><th>Costo medio</th><th>Máx.</th><th>Excesos</th></tr></thead>
            <tbody>
              {data.data.map((row) => (
                <tr key={`${row.strategy_id}-${row.scenario_id}-${row.aum_usd}`}>
                  <td className="left">{words(row.strategy_id)} · {words(row.scenario_id)}</td><td>{usd(row.aum_usd)}</td>
                  <td>{num(row.mean_expected_cost_bps, 1)} pb</td><td>{num(row.maximum_expected_cost_bps, 1)} pb</td>
                  <td className={row.breach_rows ? "down" : ""}>{row.breach_rows}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</Loadable>
      </Panel>

      <Panel className="span-2" title={`Limitaciones conocidas (${summary?.known_limitations?.length ?? 0})`}>
        <ul className="plain">{(summary?.known_limitations ?? []).map((item) => <li key={item}>{item}</li>)}</ul>
      </Panel>
    </div>
  );
}
