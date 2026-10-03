import { useMemo, useState } from "react";
import { atlasApi } from "../api";
import { LineChart } from "../components/Charts";
import { compact, day, isNumber, num, pct, tone } from "../format";
import { useApi } from "../hooks";
import type { JsonRecord, MonitorRow } from "../types";
import { Facts, Loadable, Panel } from "../ui";

const RANGES: [string, number][] = [["1M", 21], ["3M", 63], ["6M", 126], ["1A", 252], ["5A", 1260], ["Máx", Infinity]];

interface Scenario { scenario_name: string; eps_growth_pct: number; exit_pe: number; discount_rate_pct: number; future_scenario_price: number; present_value_per_share: number }
interface Ratio { ratio_id: string; ratio_name: string; period_label: string; period_end: string; period_type: string; units: string; value: number }
interface Filing { form: string; filing_date: string; document_url: string }
interface Fragment { form: string; filing_date: string; section: string; text: string; document_url: string }

export function CompanyScreen({ ticker, rows, onSelect }: {
  ticker: string;
  rows: MonitorRow[];
  onSelect: (ticker: string) => void;
}) {
  const [range, setRange] = useState(252);
  const [periodType, setPeriodType] = useState<"annual" | "quarterly">("annual");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const company = useApi((signal) => atlasApi.company(ticker, signal), ticker);
  const market = useApi((signal) => atlasApi.companyResource<JsonRecord[]>(ticker, "market", signal), ticker);
  const ratios = useApi((signal) => atlasApi.companyResource<Ratio[]>(ticker, "financials", signal), ticker);
  const valuation = useApi((signal) => atlasApi.companyResource<Scenario[]>(ticker, "valuation", signal), ticker);
  const thesis = useApi((signal) => atlasApi.companyResource<JsonRecord>(ticker, "thesis", signal), ticker);
  const evidence = useApi((signal) => atlasApi.companyResource<Fragment[]>(ticker, "evidence", signal), `${ticker}:${search}`, 0, search.length >= 3);
  const row = rows.find((item) => item.symbol === ticker);

  const points = useMemo(() => {
    const all = (market.data?.data ?? [])
      .map((bar) => ({ x: String(bar.date), y: Number(bar.adjusted_close ?? bar.close) }))
      .filter((point) => Number.isFinite(point.y));
    return Number.isFinite(range) ? all.slice(-range - 1) : all;
  }, [market.data, range]);
  const rangeReturn = points.length > 1 ? points[points.length - 1].y / points[0].y - 1 : null;

  const matrix = useMemo(() => {
    const list = (ratios.data?.data ?? []).filter((ratio) => ratio.period_type === periodType);
    const periods = [...new Map(list.map((ratio) => [ratio.period_label, ratio.period_end])).entries()]
      .sort((a, b) => a[1].localeCompare(b[1])).slice(-6).map(([label]) => label);
    const names = [...new Map(list.map((ratio) => [ratio.ratio_id, ratio])).values()];
    const value = (id: string, period: string) => list.find((ratio) => ratio.ratio_id === id && ratio.period_label === period)?.value;
    return { periods, names, value };
  }, [ratios.data, periodType]);

  const matches = useMemo(() => {
    const needle = search.toLowerCase();
    return (evidence.data?.data ?? []).filter((fragment) => fragment.text.toLowerCase().includes(needle)).slice(0, 25);
  }, [evidence.data, search]);

  const research = (company.data?.research ?? {}) as JsonRecord;
  const filings = ((research.monitoring_snapshot as JsonRecord | undefined)?.filings ?? []) as Filing[];
  const questions = ((thesis.data?.data as JsonRecord | undefined)?.open_questions ?? []) as string[];
  const hypotheses = ((thesis.data?.data as JsonRecord | undefined)?.hypotheses ?? []) as JsonRecord[];

  return (
    <div className="grid company-grid">
      <div className="ticker-row">
        {rows.map((item) => (
          <button key={item.symbol} className={item.symbol === ticker ? "active" : ""} onClick={() => onSelect(item.symbol)}>
            {item.symbol} <span className={tone(item.chg_1d)}>{pct(item.chg_1d, 1, true)}</span>
          </button>
        ))}
      </div>

      <Panel className="span-2" title={`${ticker} · ${row?.name ?? company.data?.terminal?.company_name ?? ""}`} aside={
        <>
          <span className={tone(rangeReturn)}>{pct(rangeReturn, 1, true)} en el rango</span>
          {RANGES.map(([label, sessions]) => (
            <button key={label} className={range === sessions ? "active" : ""} onClick={() => setRange(sessions)}>{label}</button>
          ))}
        </>
      }>
        <Loadable state={market}>{() => (
          <LineChart series={[{ name: ticker, color: "#ffb000", points }]} height={300} formatValue={(value) => num(value, value < 100 ? 2 : 0)} />
        )}</Loadable>
        <p className="note">Cierre ajustado por dividendos y splits. Fuente: Tiingo.</p>
      </Panel>

      <Panel title="Mercado">
        {row ? (
          <Facts rows={[
            ["Cierre", <b>{num(row.close)}</b>],
            ["Fecha", <span className={(row.sessions_behind ?? 0) > 0 ? "down" : ""}>{day(row.last_date)}{(row.sessions_behind ?? 0) > 0 ? ` · ${row.sessions_behind} ses. de atraso` : ""}</span>],
            ["1D / 5D", <><span className={tone(row.chg_1d)}>{pct(row.chg_1d, 1, true)}</span> / <span className={tone(row.chg_5d)}>{pct(row.chg_5d, 1, true)}</span></>],
            ["1M / 3M", <><span className={tone(row.chg_21d)}>{pct(row.chg_21d, 1, true)}</span> / <span className={tone(row.chg_63d)}>{pct(row.chg_63d, 1, true)}</span></>],
            ["1 año", <span className={tone(row.chg_252d)}>{pct(row.chg_252d, 1, true)}</span>],
            ["Volatilidad 1M / 1A", `${pct(row.vol_21d, 0)} / ${pct(row.vol_252d, 0)}`],
            ["vs máx / mín 52 sem.", `${pct(row.from_52w_high)} / ${pct(row.from_52w_low, 1, true)}`],
            ["Volumen", `${compact(row.volume)} (${num(row.volume_vs_21d, 2)}× media 21d)`],
            ["Peso en modelo", isNumber(row.model_weight) ? pct(row.model_weight) : "fuera de la cartera"],
            ["Puntaje de factor", num(row.factor_score, 2)],
          ]} />
        ) : <div className="empty">Sin precios guardados para {ticker}.</div>}
      </Panel>

      <Panel title="Escenarios de valoración" aside={<span className="dim">EPS × múltiplo de salida, descontado</span>}>
        <Loadable state={valuation}>{(data) => (
          <table className="data">
            <thead><tr><th className="left">Escenario</th><th>Crec. EPS</th><th>P/E salida</th><th>Descuento</th><th>Valor hoy</th><th>vs cierre</th></tr></thead>
            <tbody>
              {data.data.map((scenario) => {
                const gap = isNumber(row?.close) && row!.close ? scenario.present_value_per_share / row!.close - 1 : null;
                return (
                  <tr key={scenario.scenario_name}>
                    <td className="left">{scenario.scenario_name}</td>
                    <td>{num(scenario.eps_growth_pct, 0)}%</td>
                    <td>{num(scenario.exit_pe, 0)}×</td>
                    <td>{num(scenario.discount_rate_pct, 0)}%</td>
                    <td><b>{num(scenario.present_value_per_share)}</b></td>
                    <td className={tone(gap)}>{pct(gap, 0, true)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}</Loadable>
        <p className="note">Supuestos fijos de config/valuation_scenarios.json, iguales para todas las empresas. Sirven para comparar, no como precio objetivo.</p>
      </Panel>

      <Panel className="span-2" title="Ratios financieros (SEC)" aside={
        <>
          <button className={periodType === "annual" ? "active" : ""} onClick={() => setPeriodType("annual")}>Anual</button>
          <button className={periodType === "quarterly" ? "active" : ""} onClick={() => setPeriodType("quarterly")}>Trimestral</button>
        </>
      }>
        <Loadable state={ratios}>{() => matrix.periods.length ? (
          <table className="data">
            <thead><tr><th className="left">Ratio</th>{matrix.periods.map((period) => <th key={period}>{period}</th>)}</tr></thead>
            <tbody>
              {matrix.names.map((ratio) => (
                <tr key={ratio.ratio_id}>
                  <td className="left">{ratio.ratio_name} <span className="dim">{ratio.units}</span></td>
                  {matrix.periods.map((period) => {
                    const value = matrix.value(ratio.ratio_id, period);
                    const isGrowth = ratio.ratio_id.endsWith("_growth");
                    return <td key={period} className={isGrowth ? tone(value) : ""}>{ratio.units === "$mm" ? num(value, 0) : num(value, ratio.units === "x" ? 2 : 1)}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">Sin ratios {periodType === "annual" ? "anuales" : "trimestrales"}.</div>}</Loadable>
      </Panel>

      <Panel title={`Pendientes del expediente (${questions.length})`}>
        {hypotheses.length ? (
          <ul className="plain">{hypotheses.map((item, index) => <li key={index}><b>{String(item.status ?? "")}</b> {String(item.statement ?? "")}</li>)}</ul>
        ) : <p className="note">Sin hipótesis registradas. Se agregan con <code>scripts\run-thesis-add.ps1</code>.</p>}
        <ul className="plain">{questions.map((question, index) => <li key={index}>{question}</li>)}</ul>
      </Panel>

      <Panel title="Presentaciones recientes">
        <table className="data">
          <thead><tr><th className="left">Formulario</th><th>Fecha</th><th className="left">Documento</th></tr></thead>
          <tbody>
            {filings.map((filing) => (
              <tr key={filing.document_url}>
                <td className="left">{filing.form}</td><td>{day(filing.filing_date)}</td>
                <td className="left"><a href={filing.document_url} target="_blank" rel="noreferrer">sec.gov ↗</a></td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="note">Investigación al {day(research.as_of)} · {String(research.evidence_fragments ?? "—")} fragmentos indexados.</p>
      </Panel>

      <Panel className="span-2" title="Buscar en las presentaciones" aside={
        <form onSubmit={(event) => { event.preventDefault(); setSearch(query.trim()); }}>
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="p. ej. buyback, China, tariff" aria-label="Texto a buscar" />
          <button type="submit" disabled={query.trim().length < 3}>Buscar</button>
        </form>
      }>
        {search.length < 3 ? <div className="empty">Escribe al menos 3 letras y Enter. Busca en el texto de los 10-K, 10-Q y 8-K guardados.</div> : (
          <Loadable state={evidence}>{() => matches.length ? (
            <ul className="hits">
              {matches.map((fragment, index) => {
                const at = fragment.text.toLowerCase().indexOf(search.toLowerCase());
                const from = Math.max(0, at - 160);
                return (
                  <li key={index}>
                    <span className="dim">{fragment.form} · {day(fragment.filing_date)} · <a href={fragment.document_url} target="_blank" rel="noreferrer">fuente ↗</a></span>
                    <p>{from > 0 ? "…" : ""}{fragment.text.slice(from, at)}<mark>{fragment.text.slice(at, at + search.length)}</mark>{fragment.text.slice(at + search.length, at + search.length + 260)}…</p>
                  </li>
                );
              })}
            </ul>
          ) : <div className="empty">Sin coincidencias para “{search}”.</div>}</Loadable>
        )}
      </Panel>
    </div>
  );
}
