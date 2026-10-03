import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { API_BASE, atlasApi } from "./api";
import { LineChart, WeightBars, type ChartSeries } from "./components/Charts";
import { AtlasMark, Icon, type IconName } from "./components/Icons";
import { Card, CardHeader, EmptyState, Metric, Pill, Skeleton, StatusDot } from "./components/Primitives";
import {
  demoAutomation,
  demoBuyHold,
  demoCapacitySummary,
  demoCompany,
  demoEquity,
  demoEvidence,
  demoDecisionJournal,
  demoDraftPreflight,
  demoDraftReviews,
  demoMarket,
  demoMonthly,
  demoOptimizedEquity,
  demoOptimizationDiagnostics,
  demoExecutionImpact,
  demoFundamentalsPit,
  demoQuantRun,
  demoQuantRuns,
  demoRobustnessCost,
  demoStatisticalEvidence,
  demoForwardEvaluations,
  demoOperationsLatest,
  demoOperationsRuns,
  demoPhase4Latest,
  demoResearchDrafts,
  demoWorkQueue,
  demoStrategyComparison,
  demoStatus,
  demoWatchlist,
  demoWorld,
} from "./demo";
import { useRemoteData } from "./hooks";
import type {
  DataMode,
  EquityPoint,
  JsonRecord,
  Phase4Diagnostics,
  QuantMetrics,
  QuantSummary,
  ResourceResponse,
  FundamentalPitRow,
  CapacitySummaryRow,
  RobustnessCostRow,
  OptimizationDiagnosticRow,
  ExecutionImpactSummaryRow,
  StatisticalEvidenceRow,
  ForwardEvaluationRow,
  StrategyComparisonRow,
  StatusResponse,
  WatchlistResponse,
} from "./types";

type PageId = "overview" | "watchlist" | "company" | "quant" | "world" | "evidence" | "operations";
const ISO_DATE_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;
const phase4RequirementLabels: Record<string, string> = {
  mature_paper_forecasts: "Pronósticos paper maduros",
  complete_forward_evaluations: "Evaluaciones forward completas",
  observation_span_calendar_days: "Días calendario observados",
  independent_reconciliation: "Reconciliación independiente",
  operational_controls: "Límites operativos",
  session_continuity: "Continuidad de sesiones",
  operator_roles_ready: "Identidades owner/riesgo",
};
const phase4StatusLabels: Record<string, string> = {
  collecting_evidence: "Recolectando evidencia",
  awaiting_human_approvals: "Esperando aprobaciones humanas",
  review_ready_execution_disabled: "Lista para revisión · ejecución OFF",
};

function phase4Value(value: number | boolean | null): string {
  if (typeof value === "boolean") return value ? "Sí" : "No";
  return value === null ? "Sin dato" : String(value);
}

const navItems: { id: PageId; label: string; icon: IconName; hint: string }[] = [
  { id: "overview", label: "Control Center", icon: "grid", hint: "Estado general" },
  { id: "watchlist", label: "Watchlist", icon: "briefcase", hint: "10 empresas" },
  { id: "company", label: "Expedientes", icon: "building", hint: "Investigación" },
  { id: "quant", label: "Quant Lab", icon: "chart", hint: "Simulación" },
  { id: "world", label: "World Intel", icon: "grid", hint: "Grafo temporal" },
  { id: "evidence", label: "Evidencia", icon: "evidence", hint: "Trazabilidad" },
  { id: "operations", label: "Operaciones", icon: "pulse", hint: "Auditoría" },
];

const pageTitles: Record<PageId, { eyebrow: string; title: string; description: string }> = {
  overview: { eyebrow: "Atlas / Inicio", title: "Control Center", description: "La vista ejecutiva de tu sistema de investigación." },
  watchlist: { eyebrow: "Cobertura", title: "Watchlist", description: "Calidad, vigencia y pendientes de cada expediente." },
  company: { eyebrow: "Inteligencia empresarial", title: "Expedientes", description: "Mercado, tesis, evidencia y valoración en contexto." },
  quant: { eyebrow: "Laboratorio", title: "Quant Lab", description: "Experimentos reproducibles, comparables y sin ejecución real." },
  world: { eyebrow: "Inteligencia mundial", title: "World Intelligence", description: "Eventos, dependencias y exposición con fuente, confianza y vigencia." },
  evidence: { eyebrow: "Forense", title: "Evidence Explorer", description: "Cada cifra debe poder volver a su fuente." },
  operations: { eyebrow: "Sistema", title: "Operaciones", description: "Salud, actualizaciones y barreras de seguridad." },
};

function currentPage(): PageId {
  const candidate = window.location.hash.replace(/^#\/?/, "") as PageId;
  return navItems.some((item) => item.id === candidate) ? candidate : "overview";
}

function navigate(page: PageId) {
  window.location.hash = `/${page}`;
}

function formatDate(value?: string | null): string {
  if (!value) return "Sin fecha";
  const match = ISO_DATE_PATTERN.exec(value);
  const date = match
    ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
    : new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("es-CO", { day: "2-digit", month: "short", year: "numeric" }).format(date);
}

function formatPercent(value?: number | null, digits = 1): string {
  return typeof value === "number" && Number.isFinite(value) ? `${(value * 100).toFixed(digits)}%` : "—";
}

function formatNumber(value?: number | null, digits = 1): string {
  return typeof value === "number" && Number.isFinite(value)
    ? new Intl.NumberFormat("es-CO", { maximumFractionDigits: digits }).format(value)
    : "—";
}

function formatUsd(value?: number | null): string {
  return typeof value === "number" && Number.isFinite(value)
    ? new Intl.NumberFormat("es-CO", {
        style: "currency",
        currency: "USD",
        notation: "compact",
        maximumFractionDigits: 1,
      }).format(value)
    : "—";
}

function humanize(value?: string): string {
  if (!value) return "Sin dato";
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function record(value: unknown): JsonRecord {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as JsonRecord) : {};
}

function numberFrom(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function stringFrom(value: unknown): string | undefined {
  return typeof value === "string" ? value : undefined;
}

function metricsFrom(summary?: QuantSummary | null): QuantMetrics {
  return summary?.factor_metrics ?? summary?.metrics ?? {};
}

function extractMarketPoints(resource: ResourceResponse<JsonRecord[]>): { x: string; y: number }[] {
  const points: { x: string; y: number }[] = [];
  for (const row of resource.data) {
    const x = stringFrom(row.date) ?? stringFrom(row.timestamp);
    const y = numberFrom(row.adjusted_close) ?? numberFrom(row.adj_close) ?? numberFrom(row.close);
    if (x && y !== undefined) points.push({ x, y });
  }
  return points;
}

function extractEquityPoints(resource: ResourceResponse<EquityPoint[]>): { x: string; y: number }[] {
  return resource.data
    .filter((row) => typeof row.date === "string" && Number.isFinite(row.equity))
    .map((row) => ({ x: row.date, y: row.equity }));
}

function SafetyStrip({ mode, apiHealthy }: { mode: DataMode; apiHealthy: boolean }) {
  return (
    <div className="safety-strip" role="status">
      <span><StatusDot active={apiHealthy} />{mode === "live" ? "API local conectada" : "Modo demostración"}</span>
      <span><Icon name="shield" />Investigación únicamente</span>
      <span>Investment ready <b>NO</b></span>
      <span>Trading en vivo <b>OFF</b></span>
    </div>
  );
}

function Sidebar({ page, open, onClose }: { page: PageId; open: boolean; onClose: () => void }) {
  return (
    <aside className={`sidebar ${open ? "is-open" : ""}`} aria-label="Navegación principal">
      <div className="brand">
        <AtlasMark className="brand-mark" />
        <div><strong>ATLAS</strong><span>FORENSIC TERMINAL</span></div>
      </div>
      <button className="mobile-close" onClick={onClose} aria-label="Cerrar navegación"><Icon name="close" /></button>
      <nav>
        <span className="nav-label">Terminal</span>
        {navItems.map((item) => (
          <button
            key={item.id}
            className={page === item.id ? "is-active" : ""}
            onClick={() => { navigate(item.id); onClose(); }}
            aria-current={page === item.id ? "page" : undefined}
          >
            <Icon name={item.icon} />
            <span><strong>{item.label}</strong><small>{item.hint}</small></span>
          </button>
        ))}
      </nav>
      <div className="sidebar-foot">
        <div className="local-core"><span><StatusDot />Local core</span><small>Datos bajo tu control</small></div>
        <span className="version">Atlas v0.22 · Controlled Paper</span>
      </div>
    </aside>
  );
}

function Topbar({ page, onMenu }: { page: PageId; onMenu: () => void }) {
  const copy = pageTitles[page];
  return (
    <header className="topbar">
      <button className="menu-button" onClick={onMenu} aria-label="Abrir navegación"><Icon name="menu" /></button>
      <div className="page-heading"><span>{copy.eyebrow}</span><h1>{copy.title}</h1><p>{copy.description}</p></div>
      <div className="topbar-actions">
        <div className="command-hint"><Icon name="search" /><span>Buscar</span><kbd>⌘ K</kbd></div>
        <div className="local-badge"><StatusDot /><span>Local</span></div>
      </div>
    </header>
  );
}

function OverviewPage({ status, watchlist, mode, loading }: { status: StatusResponse; watchlist: WatchlistResponse; mode: DataMode; loading: boolean }) {
  const metrics = metricsFrom(status.quant);
  const positions = status.quant?.latest_portfolio?.positions ?? [];
  return (
    <div className="page-grid overview-grid">
      <Card className="hero-card span-8">
        <div className="hero-glow" />
        <span className="eyebrow"><StatusDot /> Sistema de investigación activo</span>
        <h2>De información dispersa<br />a <em>decisiones auditables.</em></h2>
        <p>Atlas conecta evidencia, mercado y experimentos cuantitativos sin confundir investigación con una recomendación.</p>
        <div className="hero-actions">
          <button className="primary-button" onClick={() => navigate("company")}>Explorar expedientes <Icon name="arrow" /></button>
          <button className="ghost-button" onClick={() => navigate("quant")}>Abrir Quant Lab</button>
        </div>
        <div className="hero-orbit" aria-hidden="true"><AtlasMark /><i /><i /><i /></div>
      </Card>

      <Card className="readiness-card span-4">
        <CardHeader eyebrow="Cobertura" title="Research readiness" aside={<Pill tone="good">Óptimo</Pill>} />
        <div className="readiness-number">
          {loading ? <Skeleton className="skeleton-number" /> : <strong>{watchlist.summary.research_ready}<small>/{watchlist.companies.length}</small></strong>}
          <span>expedientes listos</span>
        </div>
        <div className="progress-track"><i style={{ width: `${(watchlist.summary.research_ready / Math.max(watchlist.companies.length, 1)) * 100}%` }} /></div>
        <div className="mini-stats"><span><b>{watchlist.summary.research_partial}</b> parciales</span><span><b>{watchlist.summary.open_alerts}</b> alertas</span></div>
      </Card>

      <Card className="metric-card span-3"><Metric label="CAGR simulado" value={formatPercent(metrics.cagr)} detail="Costos incluidos · 5 bps" tone="mint" /></Card>
      <Card className="metric-card span-3"><Metric label="Sharpe · RF 0" value={formatNumber(metrics.sharpe_zero_risk_free, 2)} detail="No es rendimiento garantizado" tone="blue" /></Card>
      <Card className="metric-card span-3"><Metric label="Max drawdown" value={formatPercent(metrics.max_drawdown)} detail="Riesgo histórico simulado" tone="red" /></Card>
      <Card className="metric-card span-3"><Metric label="Validación" value={`${status.quant?.folds ?? 0} folds`} detail="Walk-forward purgado" tone="purple" /></Card>

      <Card className="watch-preview span-7">
        <CardHeader eyebrow="Universo piloto" title="Cobertura de compañías" aside={<button className="text-button" onClick={() => navigate("watchlist")}>Ver todas <Icon name="arrow" /></button>} />
        <div className="company-strip">
          {watchlist.companies.slice(0, 6).map((company) => (
            <button key={company.ticker} onClick={() => navigate("company")}>
              <span className="ticker-avatar">{company.ticker.slice(0, 2)}</span>
              <span><strong>{company.ticker}</strong><small>{company.company_name}</small></span>
              <Pill tone={company.research_readiness === "research_grade" ? "good" : "warn"}>{company.research_readiness === "research_grade" ? "Ready" : "Review"}</Pill>
            </button>
          ))}
        </div>
      </Card>

      <Card className="portfolio-card span-5">
        <CardHeader eyebrow="Última cartera experimental" title="Asignación del modelo" aside={<Pill tone="purple">Simulada</Pill>} />
        <WeightBars items={positions.map((item) => ({ label: item.symbol, value: item.target_weight, score: item.factor_score }))} />
        <div className="decision-date"><Icon name="clock" /> Decisión {formatDate(status.quant?.latest_portfolio?.decision_date)}</div>
      </Card>

      <Card className="principle-card span-4">
        <span className="big-quote">“</span>
        <blockquote>Una predicción sin linaje es solo una opinión con decimales.</blockquote>
        <p>Principio operativo de Atlas</p>
      </Card>
      <Card className="activity-card span-8">
        <CardHeader eyebrow="Pulso del sistema" title="Última actividad" aside={<Pill tone={mode === "live" ? "good" : "warn"}>{mode === "live" ? "En vivo" : "Demo"}</Pill>} />
        <div className="timeline">
          <span><i className="mint" /><b>Terminal actualizado</b><small>{formatDate(status.watchlist.generated_at)}</small></span>
          <span><i className="blue" /><b>Experimento completo</b><small>{status.quant?.run_id ?? "Sin corrida"}</small></span>
          <span><i className="purple" /><b>Auditoría Stage 2</b><small>{status.stage2_audit ? "Evidencia disponible" : "Pendiente"}</small></span>
        </div>
      </Card>
    </div>
  );
}

function WatchlistPage({ watchlist }: { watchlist: WatchlistResponse }) {
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const filtered = useMemo(
    () => watchlist.companies.filter((company) => `${company.ticker} ${company.company_name}`.toLowerCase().includes(deferredQuery)),
    [watchlist.companies, deferredQuery],
  );
  return (
    <div className="page-grid">
      <Card className="span-12 toolbar-card">
        <div className="search-field"><Icon name="search" /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Buscar ticker o compañía" aria-label="Buscar en la watchlist" /></div>
        <div className="toolbar-stats"><span><b>{watchlist.companies.length}</b> compañías</span><span><b>{watchlist.summary.research_ready}</b> listas</span><span><b>{watchlist.summary.open_alerts}</b> alertas</span></div>
      </Card>
      <Card className="span-12 table-card">
        <div className="data-table company-table" role="table" aria-label="Cobertura de compañías">
          <div className="table-row table-head" role="row"><span>Compañía</span><span>Investigación</span><span>Mercado</span><span>Pendientes</span><span>Valoración</span><span /></div>
          {filtered.map((company) => (
            <div className="table-row" role="row" key={company.ticker}>
              <span className="company-cell"><i className="ticker-avatar">{company.ticker.slice(0, 2)}</i><span><b>{company.ticker}</b><small>{company.company_name}</small></span></span>
              <span><Pill tone={company.research_readiness === "research_grade" ? "good" : "warn"}>{humanize(company.research_readiness)}</Pill></span>
              <span><b>{formatNumber(company.market_rows, 0)}</b><small className="block">hasta {formatDate(company.market_end)}</small></span>
              <span><b>{company.open_questions}</b><small className="block">preguntas</small></span>
              <span><Pill tone={company.valuation_status === "ready" ? "blue" : "warn"}>{humanize(company.valuation_status)}</Pill></span>
              <span><button className="icon-button" onClick={() => navigate("company")} aria-label={`Abrir expediente ${company.ticker}`}><Icon name="arrow" /></button></span>
            </div>
          ))}
        </div>
        {filtered.length === 0 ? <EmptyState icon="search" title="Sin coincidencias" detail="Prueba con otro ticker o nombre de compañía." /> : null}
      </Card>
    </div>
  );
}

function CompanyPage({ watchlist }: { watchlist: WatchlistResponse }) {
  const [ticker, setTicker] = useState(watchlist.companies[0]?.ticker ?? "AAPL");
  const companyState = useRemoteData((signal) => atlasApi.company(ticker, signal), demoCompany(ticker), ticker);
  const marketFallback = useMemo(() => demoMarket(ticker), [ticker]);
  const marketState = useRemoteData((signal) => atlasApi.companyResource<JsonRecord[]>(ticker, "market", signal), marketFallback, ticker);
  const company = companyState.data;
  const terminal = company.terminal;
  const marketPoints = extractMarketPoints(marketState.data);
  const price = marketPoints.at(-1)?.y;
  const firstPrice = marketPoints[0]?.y;
  const totalChange = price !== undefined && firstPrice ? price / firstPrice - 1 : undefined;
  const research = record(company.research);
  return (
    <div className="page-grid">
      <Card className="span-12 dossier-toolbar">
        <div><span className="eyebrow">Seleccionar expediente</span><div className="ticker-tabs">{watchlist.companies.map((item) => <button key={item.ticker} className={ticker === item.ticker ? "is-active" : ""} onClick={() => setTicker(item.ticker)}>{item.ticker}</button>)}</div></div>
        <Pill tone={companyState.mode === "live" ? "good" : "warn"}>{companyState.mode === "live" ? "Datos reales" : "Vista demo"}</Pill>
      </Card>
      <Card className="company-hero span-5">
        <span className="ticker-hero">{ticker.slice(0, 2)}</span>
        <span className="eyebrow">{ticker} · US equity</span>
        <h2>{terminal?.company_name ?? ticker}</h2>
        <p>Expediente forense con evidencia rastreable, hipótesis explícitas y revisión humana pendiente.</p>
        <div className="company-status-row"><Pill tone="good">Research grade</Pill><Pill tone="blue">Valuation ready</Pill></div>
        <div className="artifact-id">Artefacto <code>{company.artifact_id}</code></div>
      </Card>
      <Card className="market-card span-7">
        <CardHeader eyebrow="Serie ajustada" title="Historial de mercado" aside={<div className="price-stack"><b>{price ? `$${formatNumber(price, 2)}` : "—"}</b><span>{formatPercent(totalChange)} periodo</span></div>} />
        <LineChart series={[{ name: ticker, color: "#5adcb2", points: marketPoints }]} height={250} formatValue={(value) => `$${formatNumber(value, 0)}`} />
      </Card>
      <Card className="span-3 metric-card"><Metric label="Filas de mercado" value={formatNumber(terminal?.market_rows, 0)} detail={`${formatDate(terminal?.market_start)} — ${formatDate(terminal?.market_end)}`} tone="blue" /></Card>
      <Card className="span-3 metric-card"><Metric label="Preguntas abiertas" value={String(terminal?.open_questions ?? 0)} detail="Requieren criterio humano" tone="amber" /></Card>
      <Card className="span-3 metric-card"><Metric label="Evidencia" value={formatNumber(numberFrom(research.evidence_rows), 0)} detail="Observaciones normalizadas" tone="mint" /></Card>
      <Card className="span-3 metric-card"><Metric label="Tesis" value={`v${terminal?.thesis_version ?? "—"}`} detail={humanize(terminal?.thesis_status)} tone="purple" /></Card>
      <Card className="span-7 resources-card">
        <CardHeader eyebrow="Contenido" title="Capas disponibles" />
        <div className="resource-grid">{company.resources.map((resource) => <span key={resource}><Icon name={resource === "evidence" ? "evidence" : resource === "market" ? "chart" : "building"} /><b>{humanize(resource)}</b><small>Disponible vía API local</small><Icon name="check" /></span>)}</div>
      </Card>
      <Card className="span-5 thesis-card">
        <CardHeader eyebrow="Estado de tesis" title="Revisión humana requerida" aside={<Pill tone="warn">Draft</Pill>} />
        <p>Atlas organiza la evidencia y hace explícitas las incógnitas. La decisión final no se delega al modelo.</p>
        <button className="secondary-button" onClick={() => navigate("evidence")}>Abrir evidencia <Icon name="arrow" /></button>
      </Card>
    </div>
  );
}

function QuantPage() {
  const runsState = useRemoteData(atlasApi.quantRuns, demoQuantRuns);
  const runs = runsState.data.runs;
  const [selected, setSelected] = useState("");
  const runId = selected || runs[0]?.run_id || demoQuantRun.run_id;
  const hasLiveRun = runsState.mode === "live" && !runsState.loading && !runId.startsWith("quant-demo-");
  const runFallback = runId === demoQuantRun.run_id ? demoQuantRun : { ...demoQuantRun, run_id: runId };
  const runState = useRemoteData((signal) => atlasApi.quantRun(runId, signal), runFallback, runId, hasLiveRun);
  const equityState = useRemoteData((signal) => atlasApi.quantTable<EquityPoint[]>(runId, "equity", signal), demoEquity, runId, hasLiveRun);
  const monthlyState = useRemoteData((signal) => atlasApi.quantTable<EquityPoint[]>(runId, "baseline-monthly", signal), demoMonthly, runId, hasLiveRun);
  const buyHoldState = useRemoteData((signal) => atlasApi.quantTable<EquityPoint[]>(runId, "baseline-buy-hold", signal), demoBuyHold, runId, hasLiveRun);
  const optimizedEquityState = useRemoteData((signal) => atlasApi.quantTable<EquityPoint[]>(runId, "optimized-equity", signal), demoOptimizedEquity, runId, hasLiveRun);
  const comparisonState = useRemoteData((signal) => atlasApi.quantTable<StrategyComparisonRow[]>(runId, "strategy-comparison", signal), demoStrategyComparison, runId, hasLiveRun);
  const fundamentalsState = useRemoteData((signal) => atlasApi.quantTable<FundamentalPitRow[]>(runId, "fundamentals-pit", signal), demoFundamentalsPit, runId, hasLiveRun);
  const capacityState = useRemoteData((signal) => atlasApi.quantTable<CapacitySummaryRow[]>(runId, "capacity-summary", signal), demoCapacitySummary, runId, hasLiveRun);
  const robustnessState = useRemoteData((signal) => atlasApi.quantTable<RobustnessCostRow[]>(runId, "robustness-cost", signal), demoRobustnessCost, runId, hasLiveRun);
  const optimizationState = useRemoteData((signal) => atlasApi.quantTable<OptimizationDiagnosticRow[]>(runId, "optimization-diagnostics", signal), demoOptimizationDiagnostics, runId, hasLiveRun);
  const executionImpactState = useRemoteData((signal) => atlasApi.quantTable<ExecutionImpactSummaryRow[]>(runId, "execution-impact-summary", signal), demoExecutionImpact, runId, hasLiveRun);
  const statisticalEvidenceState = useRemoteData((signal) => atlasApi.quantTable<StatisticalEvidenceRow[]>(runId, "statistical-evidence", signal), demoStatisticalEvidence, runId, hasLiveRun);
  const forwardState = useRemoteData((signal) => atlasApi.quantTable<ForwardEvaluationRow[]>(runId, "forward-evaluations", signal), demoForwardEvaluations, runId, hasLiveRun);
  const summary = runState.data.summary;
  const metrics = metricsFrom(summary);
  const positions = summary.latest_portfolio?.positions ?? [];
  const strategies = comparisonState.data.data;
  const monitoring = runState.data.monitoring ?? {};
  const monitoringAlerts = monitoring.alerts ?? [];
  const fundamentalCoverage = numberFrom(record(summary.tournament?.fundamental_coverage).complete_fraction);
  const commonWindow = record(summary.tournament?.common_evaluation_window);
  const recentFundamentals = fundamentalsState.data.data.slice(-6).reverse();
  const capacityRows = capacityState.data.data.filter(
    (row) => row.strategy_id === "factor_momentum_low_volatility",
  );
  const highFrictionRows = robustnessState.data.data.filter(
    (row) => row.transaction_cost_bps === 25,
  );
  const latestOptimization = optimizationState.data.data.at(-1);
  const optimizedStrategy = summary.optimization?.strategy_id ?? "robust_shrunk_mean_variance";
  const impactAum = summary.optimization?.design_aum_usd ?? 1000000;
  const impactRows = executionImpactState.data.data.filter(
    (row) => row.strategy_id === optimizedStrategy && row.aum_usd === impactAum,
  );
  const statisticalEvidenceRows = statisticalEvidenceState.data.data;
  const evidenceSummary = summary.evidence ?? {};
  const forwardSummary = summary.forward_validation ?? {};
  const forwardRows = forwardState.data.data.filter(
    (row) => !forwardSummary.current_forecast_id || row.forecast_id === forwardSummary.current_forecast_id,
  );
  const universeContract = summary.universe_contract ?? {};
  const securityLifecycle = summary.security_lifecycle ?? {};
  const partialFallback = hasLiveRun && [
    runState,
    equityState,
    monthlyState,
    buyHoldState,
    optimizedEquityState,
    comparisonState,
    fundamentalsState,
    capacityState,
    robustnessState,
    optimizationState,
    executionImpactState,
    statisticalEvidenceState,
    forwardState,
  ].some((state) => state.mode !== "live");
  const chartSeries: ChartSeries[] = [
    { name: "Factor Atlas", color: "#5adcb2", points: extractEquityPoints(equityState.data) },
    { name: "Equal weight mensual", color: "#2997ff", points: extractEquityPoints(monthlyState.data) },
    { name: "Buy & hold", color: "#bf5af2", points: extractEquityPoints(buyHoldState.data) },
    { name: "Optimización robusta", color: "#ffcf70", points: extractEquityPoints(optimizedEquityState.data) },
  ];
  return (
    <div className="page-grid">
      <Card className="span-12 quant-banner">
        <div><span className="eyebrow"><Icon name="shield" /> Entorno de simulación</span><h2>Ningún resultado activa operaciones.</h2><p>Costos: {summary.transaction_cost_bps ?? 0} bps · Universo: {summary.universe?.length ?? 0} activos · Ejecución al siguiente cierre</p></div>
        <div className="run-select"><label htmlFor="run">Experimento</label><select id="run" value={runId} onChange={(event) => setSelected(event.target.value)}>{runs.map((run) => <option key={run.run_id} value={run.run_id}>{run.run_id}</option>)}</select></div>
      </Card>
      <Card className="span-8 equity-card">
        <CardHeader eyebrow="Crecimiento de $1 simulado" title="Estrategia vs. baselines" aside={<Pill tone="good">{humanize(summary.status)}</Pill>} />
        <LineChart series={chartSeries} height={300} formatValue={(value) => `${formatNumber(value, 0)}×`} />
      </Card>
      <Card className="span-4 quant-score-card">
        <span className="eyebrow">Perfil de investigación</span>
        <strong className="quant-score">{formatNumber(metrics.sharpe_zero_risk_free, 2)}</strong>
        <span>Sharpe · tasa libre de riesgo 0</span>
        <div className="score-ring" style={{ "--score": `${Math.min((metrics.sharpe_zero_risk_free ?? 0) * 72, 100)}%` } as React.CSSProperties}><span>22<small>folds</small></span></div>
        <Pill tone="warn">No investment ready</Pill>
      </Card>
      <Card className="span-3 metric-card"><Metric label="CAGR" value={formatPercent(metrics.cagr)} detail={`${formatNumber(metrics.observations, 0)} observaciones`} tone="mint" /></Card>
      <Card className="span-3 metric-card"><Metric label="Volatilidad" value={formatPercent(metrics.annualized_volatility)} detail="Anualizada" tone="blue" /></Card>
      <Card className="span-3 metric-card"><Metric label="Max drawdown" value={formatPercent(metrics.max_drawdown)} detail="Caída máxima" tone="red" /></Card>
      <Card className="span-3 metric-card"><Metric label="Turnover" value={formatNumber(metrics.annualized_turnover, 2)} detail="Anualizado" tone="amber" /></Card>
      <Card className="span-12 tournament-card">
        <CardHeader eyebrow="Mismo calendario · mismos costos" title="Torneo de estrategias" aside={<Pill tone="purple">Sin ganador automático</Pill>} />
        <p className="common-window">Ventana comparable: {formatDate(stringFrom(commonWindow.start_date))} — {formatDate(stringFrom(commonWindow.end_date))}</p>
        <div className="strategy-table" role="table" aria-label="Comparación de estrategias">
          <div className="strategy-row strategy-head" role="row"><span>Estrategia</span><span>Estado</span><span>CAGR</span><span>Sharpe</span><span>Drawdown</span><span>Rotación</span></div>
          {strategies.map((strategy) => <div className="strategy-row" role="row" key={strategy.strategy_id}>
            <span><b>{strategy.label}</b><small>{strategy.requires_fundamentals ? "SEC point-in-time" : "Señales de mercado"}</small></span>
            <span><Pill tone={strategy.status === "complete" ? "good" : "warn"}>{humanize(strategy.status)}</Pill></span>
            <span>{formatPercent(strategy.common_window_cagr ?? undefined)}</span><span>{formatNumber(strategy.common_window_sharpe ?? undefined, 2)}</span><span>{formatPercent(strategy.common_window_max_drawdown ?? undefined)}</span><span>{formatNumber(strategy.common_window_annualized_turnover ?? undefined, 2)}×</span>
          </div>)}
        </div>
        <p className="tournament-note"><Icon name="shield" /> Atlas compara evidencia; no promueve, recomienda ni conecta una estrategia con órdenes.</p>
      </Card>
      <Card className="span-12 statistical-evidence-card">
        <CardHeader
          eyebrow="Solo ventanas OOS purgadas"
          title="Statistical Evidence Lab"
          aside={<Pill tone="warn">Cohorte retrospectiva</Pill>}
        />
        <div className="evidence-governance">
          <span><b>{formatNumber(evidenceSummary.common_oos_observations, 0)}</b><small>observaciones OOS comunes</small></span>
          <span><b>{evidenceSummary.oos_folds ?? 0}</b><small>folds walk-forward</small></span>
          <span><b>{evidenceSummary.declared_total_trials ?? 0}</b><small>presupuesto de pruebas declarado</small></span>
          <span><b>{formatNumber(evidenceSummary.reality_check_p_value ?? undefined, 3)}</b><small>p conjunta · Reality Check</small></span>
        </div>
        <div className="statistical-table" role="table" aria-label="Evidencia estadística fuera de muestra">
          <div className="statistical-row strategy-head" role="row"><span>Estrategia</span><span>Sharpe OOS</span><span>IC 95% Sharpe</span><span>Prob. Sharpe deflactado</span><span>Muestra</span></div>
          {statisticalEvidenceRows.map((row) => (
            <div className="statistical-row" role="row" key={row.strategy_id}>
              <span><b>{humanize(row.strategy_id)}</b><small>{formatDate(row.oos_start_date)} — {formatDate(row.oos_end_date)}</small></span>
              <span data-label="Sharpe OOS">{formatNumber(row.sharpe_zero_risk_free ?? undefined, 2)}</span>
              <span data-label="IC 95% Sharpe">{formatNumber(row.sharpe_ci_lower ?? undefined, 2)} — {formatNumber(row.sharpe_ci_upper ?? undefined, 2)}</span>
              <span data-label="Prob. Sharpe deflactado">{formatPercent(row.deflated_sharpe_probability ?? undefined, 1)}</span>
              <span data-label="Muestra">{formatNumber(row.oos_observations, 0)}</span>
            </div>
          ))}
        </div>
        <p className="retrospective-warning"><Icon name="shield" /><span><b>No es evidencia confirmatoria.</b> Esta cohorte se registró después de haber visto resultados. El bootstrap por bloques, el Sharpe deflactado y la corrección conjunta cuantifican incertidumbre, pero no autorizan selección ni recomendación.</span></p>
      </Card>
      <Card className="span-12 forward-validation-card">
        <CardHeader
          eyebrow="Evidencia nacida después de la señal"
          title="Forward Validation Ledger"
          aside={<Pill tone={forwardSummary.chain_verified ? "good" : "warn"}>{forwardSummary.chain_verified ? "Cadena verificada" : "Revisar cadena"}</Pill>}
        />
        <div className="forward-layout">
          <div className="forward-ledger-summary">
            <span className="forward-node"><Icon name="evidence" /></span>
            <strong>{forwardSummary.ledger_records ?? 0}</strong>
            <span>señal sellada</span>
            <code>{forwardSummary.current_forecast_id ?? "replay histórico sin registro"}</code>
            <small>Emitida {formatDate(forwardSummary.current_issued_as_of)} · entrada {formatNumber(forwardSummary.entry_cost_bps, 1)} bps</small>
          </div>
          <div className="forward-horizons">
            {forwardRows.map((row) => (
              <article key={`${row.forecast_id}-${row.horizon_sessions}`}>
                <span>{row.horizon_sessions} sesiones</span>
                <strong>{row.status === "complete" ? formatPercent(row.realized_return ?? undefined, 1) : `${row.sessions_available}/${row.sessions_required}`}</strong>
                <small>{row.status === "complete" ? "retorno realizado neto" : "sesiones observadas"}</small>
                <Pill tone={row.status === "complete" ? "good" : "blue"}>{humanize(row.status)}</Pill>
              </article>
            ))}
          </div>
        </div>
        <p className="forward-rule"><Icon name="shield" /><span>Solo cuentan sesiones posteriores a la emisión. La cadena detecta reescrituras, pero no es un sistema criptográfico externo; no promueve estrategias ni genera órdenes.</span></p>
      </Card>
      {partialFallback ? <div className="partial-data-warning span-12" role="alert"><Icon name="shield" /><span><b>Datos parciales de demostración.</b> La API está activa, pero uno o más recursos de esta corrida no están disponibles. Reinicia backend y frontend con la misma versión antes de interpretar cifras.</span></div> : null}
      <Card className="span-5 monitoring-card">
        <CardHeader eyebrow="Vigilancia entre corridas" title="Salud del modelo" aside={<Pill tone={monitoringAlerts.length ? "warn" : "good"}>{humanize(monitoring.status)}</Pill>} />
        <div className="monitoring-hero"><strong>{monitoringAlerts.length}</strong><span>alertas de degradación</span></div>
        <div className="monitoring-facts"><span><b>{humanize(monitoring.baseline)}</b><small>Línea de comparación</small></span><span><b>{formatPercent(fundamentalCoverage)}</b><small>Cobertura SEC completa</small></span></div>
        {monitoringAlerts.length ? <ul>{monitoringAlerts.slice(0, 3).map((alert, index) => <li key={`${alert.id ?? "alert"}-${index}`}>{humanize(alert.id)}</li>)}</ul> : <p className="healthy-copy">Sin deterioro material frente a la línea base configurada.</p>}
      </Card>
      <Card className="span-7 lineage-card">
        <CardHeader eyebrow="Disponibilidad verificable" title="Linaje fundamental point-in-time" aside={<Pill tone="blue">SEC</Pill>} />
        <div className="lineage-list">{recentFundamentals.map((row) => <span key={`${row.symbol}-${row.decision_date}`}><b>{row.symbol}</b><span><strong>Corte {formatDate(row.decision_date)}</strong><small>Presentado {formatDate(row.fundamental_filed_date)} · disponible {formatDate(row.fundamental_available_date)}</small></span><code>{row.fundamental_source_hashes.slice(0, 10)}</code></span>)}</div>
        {recentFundamentals.length === 0 ? <EmptyState icon="evidence" title="Sin factores completos" detail="Atlas no rellenará los fundamentales que falten." /> : null}
      </Card>
      <Card className="span-6 optimization-card">
        <CardHeader eyebrow="Estimación solo con historia previa" title="Optimización robusta OOS" aside={<Pill tone={summary.optimization?.status === "complete" ? "good" : "warn"}>{humanize(summary.optimization?.status)}</Pill>} />
        <div className="optimization-hero"><strong>{formatNumber(summary.optimization?.metrics?.sharpe_zero_risk_free, 2)}</strong><span>Sharpe diagnóstico · sin selección automática</span></div>
        <div className="optimization-facts">
          <span><b>{formatNumber(latestOptimization?.training_observations, 0)}</b><small>sesiones de entrenamiento</small></span>
          <span><b>{formatPercent(latestOptimization?.maximum_weight)}</b><small>peso máximo observado</small></span>
          <span><b>{formatPercent(latestOptimization?.maximum_sector_weight)}</b><small>exposición sectorial máxima</small></span>
          <span><b>{formatPercent(latestOptimization?.maximum_participation_at_design_aum, 3)}</b><small>participación al AUM de diseño</small></span>
        </div>
        <p className="tournament-note"><Icon name="shield" /> Media y covarianza se estiman antes de cada decisión; límites de activo, sector, liquidez y volatilidad son bloqueantes.</p>
      </Card>
      <Card className="span-6 impact-card">
        <CardHeader eyebrow="Spread + raíz cuadrada del impacto" title="Execution Impact Lab" aside={<Pill tone="blue">0 órdenes</Pill>} />
        <p className="capacity-rule">Curva intradía declarada, no ticks observados. Compara el costo esperado para {formatUsd(impactAum)} de AUM.</p>
        <div className="impact-scenarios">
          {impactRows.map((row) => (
            <article key={`${row.scenario_id}-${row.aum_usd}`}>
              <span>{humanize(row.scenario_id)}</span>
              <strong>{formatNumber(row.mean_expected_cost_bps, 1)} bps</strong>
              <small>máx. {formatNumber(row.maximum_expected_cost_bps, 1)} bps · p95 ADV {formatPercent(row.p95_participation_rate, 3)}</small>
              <Pill tone={row.breach_rows ? "warn" : "good"}>{row.breach_rows} excesos</Pill>
            </article>
          ))}
        </div>
        <p className="tournament-note"><Icon name="shield" /> Diagnóstico de ejecución; no genera rutas, fills ni órdenes.</p>
      </Card>
      <Card className="span-7 capacity-lab-card">
        <CardHeader eyebrow="Liquidez antes de decidir" title="Capacity Lab" aside={<Pill tone="blue">ADV causal</Pill>} />
        <p className="capacity-rule">Cada operación usa únicamente precio y volumen disponibles hasta la fecha de decisión. El límite diagnóstico es {formatPercent(summary.capacity?.participation_limit, 0)} del ADV diario.</p>
        <div className="capacity-scenarios">
          {capacityRows.map((row) => (
            <article key={`${row.strategy_id}-${row.aum_usd}`}>
              <span>{formatUsd(row.aum_usd)} AUM</span>
              <strong>{formatPercent(row.max_participation_rate ?? undefined, 3)}</strong>
              <small>participación máxima</small>
              <Pill tone={row.breach_rows > 0 ? "warn" : "good"}>{row.breach_rows} excesos</Pill>
            </article>
          ))}
        </div>
        <p className="tournament-note"><Icon name="shield" /> Escenarios técnicos; Atlas no decide cuánto capital desplegar.</p>
      </Card>
      <Card className="span-5 universe-card">
        <CardHeader eyebrow="Integridad del universo" title="Membresía temporal" aside={<Pill tone={universeContract.survivorship_controlled ? "good" : "warn"}>{universeContract.survivorship_controlled ? "Controlado" : "Abierto"}</Pill>} />
        <div className="universe-mode"><Icon name="evidence" /><span><b>{humanize(universeContract.membership_mode)}</b><small>{universeContract.membership_records ?? 0} registros · {universeContract.symbols ?? 0} símbolos</small></span></div>
        <div className="universe-facts"><span><b>{universeContract.survivorship_controlled ? "SÍ" : "NO"}</b><small>Supervivencia controlada</small></span><span><b>{universeContract.delistings_included ? "SÍ" : "NO"}</b><small>Salidas incluidas</small></span><span><b>{securityLifecycle.verified_exit_events ?? 0}</b><small>Retornos terminales</small></span><span><b>{securityLifecycle.forced_primary_exits ?? 0}</b><small>Salidas realmente forzadas</small></span></div>
        <p>{universeContract.backfilled_current_snapshot ? "El piloto actual retroproyecta la lista de hoy. Atlas lo conserva como comparación limitada." : `Las decisiones respetan intervalos efectivos y liquidan al último cierre verificado. Estado: ${humanize(securityLifecycle.status)}.`}</p>
      </Card>
      <Card className="span-12 robustness-card">
        <CardHeader eyebrow="Fricción extrema · 25 bps" title="Robustez por estrategia" aside={<Pill tone="purple">Sin selección automática</Pill>} />
        <div className="strategy-table" role="table" aria-label="Robustez bajo costos altos">
          <div className="robustness-row strategy-head" role="row"><span>Estrategia</span><span>CAGR</span><span>Δ CAGR</span><span>Sharpe</span><span>Δ Sharpe</span></div>
          {highFrictionRows.map((row) => (
            <div className="robustness-row" role="row" key={`${row.strategy_id}-${row.scenario_id}`}>
              <span><b>{humanize(row.strategy_id)}</b><small>{row.transaction_cost_bps} bps por rotación</small></span>
              <span>{formatPercent(row.cagr ?? undefined)}</span>
              <span>{formatPercent(row.cagr_delta_vs_base ?? undefined)}</span>
              <span>{formatNumber(row.sharpe_zero_risk_free ?? undefined, 2)}</span>
              <span>{formatNumber(row.sharpe_delta_vs_base ?? undefined, 2)}</span>
            </div>
          ))}
        </div>
      </Card>
      <Card className="span-5 portfolio-card">
        <CardHeader eyebrow="Snapshot experimental" title="Última asignación" aside={<Pill tone="purple">Research only</Pill>} />
        <WeightBars items={positions.map((position) => ({ label: position.symbol, value: position.target_weight, score: position.factor_score }))} />
      </Card>
      <Card className="span-7 limitations-card">
        <CardHeader eyebrow="Lo que el número no cuenta" title="Limitaciones conocidas" />
        <ul>{(summary.known_limitations ?? []).map((limitation) => <li key={limitation}><Icon name="shield" /><span>{limitation}</span></li>)}</ul>
      </Card>
    </div>
  );
}

function WorldIntelligencePage() {
  const worldState = useRemoteData(atlasApi.latestWorld, demoWorld);
  const world = worldState.data;
  const summary = world.summary;
  const counts = summary.counts;
  const agents = world.world_agents;
  const risks = useMemo(
    () => [...world.risk_summary].sort((a, b) => Math.abs(b.net_pressure) - Math.abs(a.net_pressure)).slice(0, 8),
    [world.risk_summary],
  );
  const events = useMemo(
    () => [...world.events].sort((a, b) => b.severity - a.severity).slice(0, 6),
    [world.events],
  );
  const tradeFlows = world.trade_flows.filter((flow) => flow.status === "available").slice(0, 6);
  const entityTypes = Object.entries(summary.entity_types ?? {}).sort(([, a], [, b]) => b - a);
  const auditPassed = record(world.audit).blocking_checks_passed === true;

  return (
    <div className="page-grid world-grid">
      <Card className="span-8 world-hero">
        <div>
          <span className="eyebrow"><StatusDot active={auditPassed} /> Corrida mundial verificable</span>
          <h2>Un mapa causal del mundo,<br /><em>no una bola de cristal.</em></h2>
          <p>Atlas enlaza hechos públicos, relaciones corporativas y comercio para mostrar por qué una entidad puede estar expuesta. Cada camino conserva su fuente, confianza y vigencia.</p>
          <div className="world-provider-row">
            {summary.providers.map((provider) => <span key={provider}>{humanize(provider)}</span>)}
          </div>
        </div>
        <div className="world-graph" aria-label="Capas conectadas del grafo temporal">
          <i className="graph-edge edge-a" /><i className="graph-edge edge-b" /><i className="graph-edge edge-c" />
          <span className="graph-core"><AtlasMark /><b>ATLAS</b></span>
          <span className="graph-node node-company">Empresas</span>
          <span className="graph-node node-country">Países</span>
          <span className="graph-node node-event">Eventos</span>
          <span className="graph-node node-asset">Activos</span>
        </div>
      </Card>

      <Card className="span-4 world-audit-card">
        <CardHeader eyebrow="Trust layer" title="Integridad de la corrida" aside={<Pill tone={auditPassed ? "good" : "warn"}>{auditPassed ? "Aprobada" : "Revisar"}</Pill>} />
        <div className="world-audit-score"><strong>{auditPassed ? "PASS" : "HOLD"}</strong><span>controles bloqueantes</span></div>
        <div className="world-run-facts">
          <span><b>{formatDate(summary.observed_at)}</b><small>observado</small></span>
          <span><b>{world.tables.length}</b><small>tablas trazables</small></span>
          <span><b>{summary.orders_sent}</b><small>órdenes</small></span>
        </div>
        <code>{summary.run_id}</code>
      </Card>

      <Card className="span-3 metric-card"><Metric label="Entidades" value={formatNumber(counts.entities, 0)} detail={`${entityTypes.length} tipos canónicos`} tone="mint" /></Card>
      <Card className="span-3 metric-card"><Metric label="Relaciones" value={formatNumber(counts.relations, 0)} detail="Con confianza y vigencia" tone="blue" /></Card>
      <Card className="span-3 metric-card"><Metric label="Eventos" value={formatNumber(counts.events, 0)} detail={`${formatNumber(counts.event_links, 0)} enlaces`} tone="amber" /></Card>
      <Card className="span-3 metric-card"><Metric label="Exposiciones" value={formatNumber(counts.exposures, 0)} detail="Caminos reproducibles" tone="purple" /></Card>

      <Card className="span-7 world-risk-card">
        <CardHeader eyebrow="Exposure radar" title="Presión diagnóstica por entidad" aside={<Pill tone="warn">No es probabilidad</Pill>} />
        <div className="risk-list">
          {risks.map((risk) => {
            const magnitude = Math.min(Math.abs(risk.net_pressure), 1);
            const opportunity = risk.net_pressure < 0;
            return (
              <article key={risk.entity_id}>
                <span className="risk-rank">{risk.entity_type.slice(0, 2).toUpperCase()}</span>
                <span className="risk-copy"><b>{risk.entity_name}</b><small>{humanize(risk.entity_type)} · {risk.event_count} eventos</small></span>
                <span className="risk-track"><i className={opportunity ? "opportunity" : "adverse"} style={{ width: `${magnitude * 100}%` }} /></span>
                <strong className={opportunity ? "opportunity" : "adverse"}>{formatNumber(risk.net_pressure, 3)}</strong>
              </article>
            );
          })}
        </div>
        <p className="world-method-note"><Icon name="shield" /> Índice conservador de exposición transmitida; no estima retorno, pérdida ni probabilidad de un evento.</p>
      </Card>

      <Card className="span-5 world-event-card">
        <CardHeader eyebrow="Event stream" title="Eventos con mayor severidad" aside={<Pill tone={worldState.mode === "live" ? "good" : "warn"}>{worldState.mode === "live" ? "API" : "Demo"}</Pill>} />
        <div className="world-event-list">
          {events.map((event) => (
            <article key={event.event_id}>
              <i className={event.tone < 0 ? "adverse" : "opportunity"} />
              <span><b>{event.title}</b><small>{formatDate(event.event_time)} · {humanize(event.event_type)}</small></span>
              {event.source_url ? <a href={event.source_url} target="_blank" rel="noreferrer" aria-label={`Abrir fuente de ${event.title}`}><Icon name="arrow" /></a> : null}
            </article>
          ))}
        </div>
      </Card>

      <Card className="span-5 world-trade-card">
        <CardHeader eyebrow="Supply chains" title="Dependencias comerciales observadas" aside={<Pill tone="blue">UN Comtrade</Pill>} />
        <div className="trade-list">
          {tradeFlows.map((flow) => (
            <article key={`${flow.reporter_iso3}-${flow.partner_iso3}-${flow.commodity_code}`}>
              <span className="trade-route"><b>{flow.reporter_iso3}</b><Icon name="arrow" /><b>{flow.partner_iso3}</b></span>
              <span><b>{flow.commodity_name}</b><small>HS {flow.commodity_code} · {flow.period}</small></span>
              <span className="trade-value"><b>{formatUsd(flow.bilateral_value_usd)}</b><small>{formatPercent(flow.bilateral_share)} bilateral</small></span>
            </article>
          ))}
          {tradeFlows.length === 0 ? <EmptyState icon="evidence" title="Sin flujos disponibles" detail="La fuente pública no devolvió observaciones para este corte." /> : null}
        </div>
      </Card>

      <Card className="span-7 world-agents-card">
        <CardHeader eyebrow="Research cell" title="Agentes especializados" aside={<Pill tone="purple">Revisión humana</Pill>} />
        <div className="agent-score-strip">
          <span><b>{agents?.summary.agents ?? 0}</b><small>agentes</small></span>
          <span><b>{agents?.summary.evidence_items ?? 0}</b><small>evidencias selladas</small></span>
          <span><b>{agents?.summary.model_successes ?? 0}/{agents?.summary.model_requests ?? 0}</b><small>borradores válidos</small></span>
          <span><b>{agents?.summary.accepted_proposals ?? 0}</b><small>aceptados</small></span>
        </div>
        <div className="world-agent-list">
          {agents?.proposals.map((proposal) => (
            <article key={proposal.proposal_id}>
              <i><Icon name="evidence" /></i>
              <span><b>{proposal.agent_name}</b><small>{proposal.evidence_ids.length} evidencias · {humanize(proposal.model_status)}</small><p>{proposal.overview}</p></span>
              <Pill tone="warn">Sin revisar</Pill>
            </article>
          )) ?? <EmptyState icon="evidence" title="Sin propuestas" detail="Ejecuta los agentes sobre una corrida mundial completa." />}
        </div>
      </Card>

      <Card className="span-12 world-governance-card">
        <div><span className="eyebrow">Frontera de seguridad</span><h2>World Intelligence explica exposición; no decide una inversión.</h2></div>
        <div className="world-governance-facts">
          <span><StatusDot active /> Fuentes trazadas</span>
          <span><StatusDot active /> Revisión humana</span>
          <span><StatusDot active={false} /> Recomendación nula</span>
          <span><StatusDot active={false} /> Trading apagado</span>
        </div>
      </Card>
    </div>
  );
}

function EvidencePage({ watchlist }: { watchlist: WatchlistResponse }) {
  const [ticker, setTicker] = useState(watchlist.companies[0]?.ticker ?? "AAPL");
  const [query, setQuery] = useState("");
  const evidenceState = useRemoteData((signal) => atlasApi.companyResource<JsonRecord[]>(ticker, "evidence", signal), demoEvidence(ticker), ticker);
  const decisionState = useRemoteData(atlasApi.latestDecisions, demoDecisionJournal);
  const deferredQuery = useDeferredValue(query.toLowerCase());
  const rows = useMemo(() => evidenceState.data.data.filter((row) => JSON.stringify(row).toLowerCase().includes(deferredQuery)), [evidenceState.data.data, deferredQuery]);
  const journal = decisionState.data.summary;
  return (
    <div className="page-grid">
      <Card className="span-12 decision-journal-card">
        <CardHeader eyebrow="Decision Journal v0.10" title="¿Qué tan bien calibramos nuestras hipótesis?" aside={<Pill tone={decisionState.mode === "live" ? "good" : "warn"}>{decisionState.mode === "live" ? "API" : "Demo"}</Pill>} />
        <div className="decision-layout">
          <div className="decision-score">
            <strong>{typeof journal.mean_brier_score === "number" ? formatNumber(journal.mean_brier_score, 3) : "—"}</strong>
            <span>Brier medio</span>
            <small>0 es perfecto; solo usa resoluciones con probabilidad y evidencia.</small>
          </div>
          <div className="decision-facts">
            <span><b>{journal.hypotheses_total}</b><small>hipótesis humanas</small></span>
            <span><b>{journal.open_hypotheses}</b><small>abiertas</small></span>
            <span><b>{journal.resolved_hypotheses}</b><small>resueltas</small></span>
            <span><b>{journal.scored_resolutions}/{journal.minimum_scored_resolutions}</b><small>muestra calificable</small></span>
          </div>
        </div>
        <p className="decision-rule"><Icon name="shield" /><span>{journal.sample_status === "descriptive_sample_available" ? "Existe una muestra descriptiva, pero Atlas todavía no emite una conclusión automática." : "Muestra insuficiente: Atlas muestra el registro, pero no afirma calibración ni genera recomendaciones."}</span></p>
      </Card>
      <Card className="span-4 evidence-intro">
        <span className="evidence-symbol"><Icon name="evidence" /></span>
        <span className="eyebrow">Cadena de custodia</span>
        <h2>La evidencia antes que la narrativa.</h2>
        <p>Filtra los hechos normalizados del expediente. El frontend muestra la fuente declarada sin alterar el artefacto.</p>
        <div className="evidence-count"><b>{evidenceState.data.meta?.total ?? rows.length}</b><span>registros disponibles</span></div>
      </Card>
      <Card className="span-8 evidence-list-card">
        <div className="evidence-toolbar">
          <select value={ticker} onChange={(event) => setTicker(event.target.value)} aria-label="Seleccionar compañía">{watchlist.companies.map((company) => <option key={company.ticker}>{company.ticker}</option>)}</select>
          <div className="search-field"><Icon name="search" /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Filtrar concepto, formulario o fuente" aria-label="Filtrar evidencia" /></div>
          <Pill tone={evidenceState.mode === "live" ? "good" : "warn"}>{evidenceState.mode === "live" ? "API" : "Demo"}</Pill>
        </div>
        <div className="evidence-list">
          {rows.map((row, index) => {
            const concept = stringFrom(row.concept) ?? stringFrom(row.metric) ?? stringFrom(row.name) ?? `Registro ${index + 1}`;
            const value = numberFrom(row.value);
            return <article key={`${concept}-${index}`}><span className="evidence-node"><i /></span><div><span className="eyebrow">{stringFrom(row.form) ?? "Documento"} · {formatDate(stringFrom(row.filing_date) ?? stringFrom(row.date))}</span><h3>{concept}</h3><p>{stringFrom(row.source) ?? "Fuente declarada en el artefacto"}</p></div><div className="evidence-value"><b>{value === undefined ? "Ver dato" : formatNumber(value, 0)}</b><small>{stringFrom(row.unit) ?? ""}</small></div></article>;
          })}
          {rows.length === 0 ? <EmptyState icon="search" title="Sin evidencia coincidente" detail="Cambia el filtro para ampliar la búsqueda." /> : null}
        </div>
      </Card>
    </div>
  );
}

function OperationsPage({ status }: { status: StatusResponse }) {
  const automationState = useRemoteData(atlasApi.automationRuns, demoAutomation);
  const operationsState = useRemoteData(atlasApi.latestOperations, demoOperationsLatest);
  const historyState = useRemoteData(atlasApi.operationsRuns, demoOperationsRuns);
  const phase4State = useRemoteData(atlasApi.latestPhase4, demoPhase4Latest);
  const diagnosisState = useRemoteData<Phase4Diagnostics | null>(atlasApi.phase4Status, null);
  const diagnosis = diagnosisState.data;
  const workState = useRemoteData(atlasApi.latestWork, demoWorkQueue);
  const draftState = useRemoteData(atlasApi.latestDrafts, demoResearchDrafts);
  const preflightState = useRemoteData(atlasApi.latestDraftPreflight, demoDraftPreflight);
  const reviewState = useRemoteData(atlasApi.latestDraftReviews, demoDraftReviews);
  const operations = operationsState.data;
  const phase4 = phase4State.data;
  const health = operations.health;
  const cycleStatus = operations.summary.status;
  const shadow = operations.summary.shadow_portfolio;
  const work = workState.data;
  const drafts = draftState.data;
  const preflight = preflightState.data.summary;
  const reviewMetrics = reviewState.data.metrics;
  const latestReview = reviewState.data.latest_review;
  const operationsConnected = operationsState.mode === "live";
  const healthy = operationsConnected && cycleStatus === "complete" && health.status === "healthy";
  const phase4Connected = phase4State.mode === "live";
  const phase4Healthy = phase4Connected
    && !!diagnosis?.operational_artifacts.every((artifact) => artifact.current)
    && phase4.reconciliation.blocking_checks_passed
    && phase4.controls.hard_limits_passed
    && phase4.session_continuity.blocking_checks_passed;
  const systemChecks = [
    ["API Research Ops", operationsConnected, API_BASE],
    ["Almacén analítico", health.warehouse.available, "DuckDB local"],
    ["Datos de mercado", health.market_data.status === "fresh", `${humanize(health.market_data.status)} · ${formatDate(health.market_data.latest_date)}`],
    ["Ledger prospectivo", health.forward_ledger.chain_verified, `${health.forward_ledger.records ?? 0} registros verificados`],
    ["Modo de investigación", status.system.research_only, "Barrera activa"],
    ["Trading en vivo", false, "Deshabilitado por diseño"],
  ] as const;
  return (
    <div className="page-grid">
      <Card className="span-12 phase4-diagnostic">
        <CardHeader eyebrow="Fase 4 · Estado actual" title="Integridad de la captura paper"
          aside={<Pill tone={diagnosis ? "warn" : "neutral"}>{diagnosis ? "Diagnóstico local" : "Sin diagnóstico"}</Pill>} />
        {diagnosisState.loading ? <Skeleton /> : diagnosis ? <>
          <p>Corte {formatDate(diagnosis.as_of)}. Consulta de solo lectura. Las fechas históricas omitidas permanecen bloqueadas.</p>
          <div className="phase4-metrics">
            <span><b>{diagnosis.continuity.captured_eligible_sessions ?? "—"}</b><small>capturas válidas después de entrada</small></span>
            <span><b>{diagnosis.continuity.missing_sessions ?? "—"}</b><small>faltantes entre pronósticos</small></span>
            <span><b>{diagnosis.continuity.excluded_entry_sessions ?? "—"}</b><small>registros de entrada excluidos</small></span>
            <span><b>{diagnosis.maturity.mature_forecasts}/3</b><small>pronósticos maduros</small></span>
          </div>
          <h3>Mercado por posición</h3>
          <p>Última fecha global: {formatDate(diagnosis.market.global_latest_date)} · Sesión requerida: {formatDate(diagnosis.market.required_market_date)}</p>
          <div className="diagnostic-table"><table><thead><tr><th>Activo</th><th>Último precio</th><th>Fechas sin retorno</th></tr></thead><tbody>
            {diagnosis.market.positions.map((position) => <tr key={position.symbol}>
              <td>{position.symbol}</td><td>{formatDate(position.latest_date)}</td>
              <td>{position.missing_return_dates.length ? position.missing_return_dates.join(", ") : "Cobertura completa"}</td>
            </tr>)}
          </tbody></table></div>
          <h3>Revisión necesaria</h3>
          {diagnosis.rejected_forecasts?.length ? <p>{diagnosis.rejected_forecasts.length} pronósticos sellados incumplen los límites de cartera sombra. El ciclo se detiene antes de escribir evidencia.</p> : null}
          {diagnosis.quarantined_forecasts?.length ? <p>{diagnosis.quarantined_forecasts.length} pronósticos en cuarentena firmada: siguen sellados y visibles, no abren cuenta ni cuentan para madurez.</p> : null}
          {diagnosis.closed_accounts?.length ? <p>{diagnosis.closed_accounts.length} cuentas paper cerradas · {diagnosis.closed_accounts.filter((account) => account.counts_toward_gate).length} maduras · {diagnosis.closed_accounts.filter((account) => !account.counts_toward_gate).length} retiradas o vencidas, excluidas de la compuerta.</p> : null}
          {diagnosis.limit_coherence && diagnosis.limit_coherence.status !== "coherent" ? <p>Límites incoherentes: {diagnosis.limit_coherence.violations.join("; ")}</p> : null}
          <ul>{diagnosis.actions.map((action) => <li key={action.code}>{action.message}</li>)}</ul>
          <p>Artefactos vigentes: {diagnosis.operational_artifacts.filter((artifact) => artifact.current).length}/{diagnosis.operational_artifacts.length} · Cadenas verificadas: {Object.values(diagnosis.ledgers).filter((ledger) => ledger.chain_verified).length}/{Object.keys(diagnosis.ledgers).length}</p>
          <p>Órdenes: 0 · Trading real deshabilitado · Sin recomendación</p>
        </> : <p role="status">{diagnosisState.error ?? "No hay diagnóstico disponible."} Conecta la API para consultar el estado real. Esta sección no usa datos de demostración.</p>}
      </Card>
      <Card className="span-12 phase4-card">
        <CardHeader
          eyebrow="Fase 4 · Operación controlada"
          title="Último ciclo archivado de Fase 4"
          aside={<Pill tone={phase4Connected ? "good" : "warn"}>{phase4Connected ? "API" : "Demo"}</Pill>}
        />
        <div className="phase4-layout">
          <div className="phase4-state" role="status">
            <span className="eyebrow"><StatusDot active={phase4Healthy} /> {phase4StatusLabels[phase4.summary.status] ?? humanize(phase4.summary.status)}</span>
            <h2>{!phase4Healthy ? "Revisar diagnóstico actual antes de usar este ciclo." : phase4.promotion.evidence_ready ? "Evidencia lista para revisión humana." : "Atlas está acumulando historial prospectivo."}</h2>
            <p>{phase4Connected ? `Corte ${formatDate(phase4.summary.as_of)}. Solo cuentan sesiones posteriores al pronóstico y capturadas a tiempo.` : "Vista demostrativa: conecta la API local para ver la evidencia real de esta laptop."}</p>
            <div className="phase4-metrics">
              <span><b>{phase4.paper_sessions.prospective_eligible_sessions}/{phase4.paper_sessions.minimum_mature_sessions}</b><small>sesiones por pronóstico</small></span>
              <span><b>{phase4.paper_sessions.mature_forecasts}/{phase4.paper_sessions.minimum_mature_forecasts}</b><small>pronósticos maduros</small></span>
              <span><b>{phase4.reconciliation.discrepancies}</b><small>discrepancias</small></span>
              <span><b>{phase4.session_continuity.missing_sessions}</b><small>sesiones perdidas</small></span>
            </div>
          </div>
          <div className="promotion-gate">
            <span className="eyebrow">Compuerta de promoción</span>
            <div className="promotion-requirements">
              {phase4.requirements.map((requirement) => (
                <span key={requirement.id}>
                  <StatusDot active={requirement.passed} />
                  <span><b>{phase4RequirementLabels[requirement.id] ?? humanize(requirement.id)}</b><small>{phase4Value(requirement.actual)} / {phase4Value(requirement.required)}</small></span>
                  <Pill tone={requirement.passed ? "good" : "blue"}>{requirement.passed ? "Listo" : "Pendiente"}</Pill>
                </span>
              ))}
            </div>
          </div>
        </div>
        <div className="phase4-barriers">
          <span><Icon name="shield" /><b>Kill switch</b><small>{phase4.controls.paper_kill_switch_engaged ? "ACTIVADO" : "Disponible"}</small></span>
          <span><Icon name="check" /><b>Reconciliación</b><small>{phase4.reconciliation.blocking_checks_passed ? "Aprobada" : "Bloqueada"}</small></span>
          <span><Icon name="pulse" /><b>Continuidad</b><small>{phase4.session_continuity.blocking_checks_passed ? `${formatNumber(phase4.session_continuity.capture_rate * 100, 1)}% capturado` : `${phase4.session_continuity.missing_sessions} faltantes`}</small></span>
          <span><Icon name="shield" /><b>Identidades</b><small>{phase4.operator_identity.roles_ready_for_pilot_review ? "Owner + riesgo separados" : "Inscripción pendiente"}</small></span>
          <span><Icon name="clock" /><b>Aprobaciones</b><small>{phase4.promotion.approvals_complete ? "Completas" : "Aún no aplican"}</small></span>
          <span><Icon name="shield" /><b>Ejecución real</b><small>Deshabilitada</small></span>
          <span><Icon name="pulse" /><b>Órdenes</b><small>{phase4.orders_sent}</small></span>
        </div>
      </Card>
      <Card className="span-7 operations-hero">
        <span className="eyebrow"><StatusDot active={healthy} /> Ciclo autónomo · {humanize(cycleStatus)}</span>
        <h2>{healthy ? "Atlas está operativo." : operationsConnected ? "Atlas necesita atención." : "Esperando el primer ciclo v0.13."}</h2>
        <p>{operationsConnected ? `Último corte ${formatDate(operations.summary.as_of)}. El sistema observa, valida y alerta; ninguna etapa puede enviar órdenes.` : "El endpoint operativo aún no está disponible. Los valores visibles en esta tarjeta son demostrativos y no describen el runtime local."}</p>
        <div className="ops-health-line">
          <span><b>{health.market_data.symbols ?? 0}</b><small>símbolos</small></span>
          <span><b>{health.forward_ledger.records ?? 0}</b><small>pronósticos sellados</small></span>
          <span><b>{formatNumber(health.disk.free_gb ?? undefined, 1)}</b><small>GB libres</small></span>
        </div>
        <code>{operations.run_id}</code>
      </Card>
      <Card className="span-5 safety-card">
        <Icon name="shield" />
        <span className="eyebrow">Guardrail crítico</span>
        <h2>Live trading OFF</h2>
        <p>La API admite GET y OPTIONS. No existe un camino de órdenes desde esta interfaz.</p>
      </Card>
      <Card className="span-5 checks-card">
        <CardHeader eyebrow="Diagnóstico v0.13" title="Controles del sistema" aside={<Pill tone={operationsState.mode === "live" ? "good" : "warn"}>{operationsState.mode === "live" ? "API" : "Demo"}</Pill>} />
        <div className="check-list">{systemChecks.map(([label, ok, detail]) => <span key={label}><StatusDot active={ok} /><span><b>{label}</b><small>{detail}</small></span><Pill tone={ok ? "good" : label === "Trading en vivo" ? "blue" : "warn"}>{ok ? "OK" : label === "Trading en vivo" ? "OFF" : "Revisar"}</Pill></span>)}</div>
      </Card>
      <Card className="span-7 automation-card">
        <CardHeader eyebrow="Ledger operativo" title="Ciclos Research Operations" aside={<Pill tone={historyState.mode === "live" ? "good" : "warn"}>{historyState.data.count} runs</Pill>} />
        <div className="run-list">{historyState.data.runs.map((run) => <span key={run.run_id}><i><Icon name={run.status === "blocked" ? "shield" : "check"} /></i><span><b>{formatDate(run.as_of)}</b><small>{humanize(run.status)} · {run.alerts.total} alertas</small></span><code>{run.latest_quant_run_id?.slice(0, 18) ?? "Sin quant"}</code></span>)}</div>
      </Card>
      <Card className="span-4 ops-alerts-card">
        <CardHeader eyebrow="Acciones" title="Alertas operativas" aside={<Pill tone={operations.alerts.length ? "warn" : "good"}>{operations.alerts.length}</Pill>} />
        {operations.alerts.length ? <div className="ops-alert-list">{operations.alerts.map((alert) => <article key={alert.id}><Icon name="shield" /><span><b>{alert.message}</b><small>{alert.action}</small></span><Pill tone={alert.severity === "critical" ? "warn" : "blue"}>{humanize(alert.severity)}</Pill></article>)}</div> : <p className="healthy-copy"><Icon name="check" /> No hay condiciones operativas pendientes en el último ciclo.</p>}
      </Card>
      <Card className="span-4 shadow-card">
        <CardHeader eyebrow="Paper only" title="Shadow Portfolio" aside={<Pill tone={shadow?.active_accounts ? "good" : "blue"}>{shadow?.active_accounts ? "Activo" : "En espera"}</Pill>} />
        <div className="shadow-account-state"><strong>{shadow?.accounts ?? 0}</strong><span>cuenta simulada</span></div>
        <div className="shadow-facts">
          <span><b>{formatUsd(shadow?.initial_notional_usd)}</b><small>notional inicial</small></span>
          <span><b>{shadow?.awaiting_entry_accounts ?? 0}</b><small>esperando sesión futura</small></span>
          <span><b>{shadow?.orders_sent ?? 0}</b><small>órdenes enviadas</small></span>
        </div>
        <p><Icon name="shield" /> Sin bróker, credenciales, apalancamiento ni dinero real.</p>
      </Card>
      <Card className="span-4 daily-ops-card">
        <CardHeader eyebrow="Ingesta" title="Investigación diaria" aside={<Pill tone={automationState.mode === "live" ? "good" : "warn"}>{automationState.data.count} runs</Pill>} />
        <div className="run-list">{automationState.data.runs.slice(0, 3).map((run, index) => <span key={`${stringFrom(run.run_id) ?? stringFrom(run.as_of) ?? index}`}><i><Icon name="pulse" /></i><span><b>{formatDate(stringFrom(run.as_of) ?? stringFrom(run.generated_at))}</b><small>{humanize(stringFrom(run.status) ?? "complete")}</small></span><code>{formatNumber(numberFrom(run.companies) ?? numberFrom(run.tickers), 0)} compañías</code></span>)}</div>
      </Card>
      <Card className="span-12 work-queue-card">
        <CardHeader eyebrow="Research Work Queue v0.11" title="Trabajo propuesto, nunca ejecutado en silencio" aside={<Pill tone={workState.mode === "live" ? "good" : "warn"}>{workState.mode === "live" ? "API" : "Demo"}</Pill>} />
        <div className="work-queue-layout">
          <div className="work-summary">
            <span><b>{work.summary.tasks_total}</b><small>propuestas</small></span>
            <span><b>{work.summary.priority.high}</b><small>prioridad alta</small></span>
            <span><b>{work.summary.local_llm_candidates}</b><small>candidatas Ollama</small></span>
            <span><b>{work.summary.tasks_executed}</b><small>ejecutadas</small></span>
          </div>
          <div className="work-list">
            {work.tasks.slice(0, 5).map((task) => (
              <article key={task.task_id}>
                <i><Icon name={task.capability === "system_wait" ? "clock" : task.capability === "local_llm_cited_draft" ? "pulse" : "shield"} /></i>
                <span><b>{task.title}</b><small>{task.ticker ? `${task.ticker} · ` : ""}{humanize(task.capability)}</small></span>
                <Pill tone={task.priority === "high" ? "warn" : task.priority === "low" ? "blue" : "purple"}>{humanize(task.priority)}</Pill>
              </article>
            ))}
          </div>
        </div>
        <p className="work-rule"><Icon name="shield" /> La cola solo organiza propuestas trazables: red, cambios de código, credenciales, bróker y órdenes permanecen en cero.</p>
      </Card>
      <Card className="span-12 local-drafts-card">
        <CardHeader eyebrow="Local Draft Worker v0.12" title="Ollama redacta; una persona decide" aside={<Pill tone={draftState.mode === "live" ? "good" : "warn"}>{draftState.mode === "live" ? "API" : "Demo"}</Pill>} />
        <div className="relevance-gate-strip" role="status">
          <span><StatusDot active={preflight.status === "ready"} /><b>Evidence Planner v0.15</b></span>
          <span><b>{preflight.tasks_ready}/{preflight.tasks_inspected}</b> relevantes</span>
          <span><b>{preflight.tasks_planned}</b> planificadas</span>
          <span><b>{preflight.tasks_blocked}</b> bloqueados</span>
          <span><b>{preflight.model_requests}</b> llamadas al modelo</span>
          <Pill tone={preflightState.mode === "live" && preflight.status === "ready" ? "good" : preflight.status === "blocked" ? "warn" : "blue"}>{preflightState.mode === "live" ? humanize(preflight.status) : "Demo"}</Pill>
        </div>
        <div className="draft-layout">
          <div className="draft-summary">
            <span><b>{drafts.summary.drafts_created}</b><small>borradores citados</small></span>
            <span><b>{drafts.summary.review_pending}</b><small>revisión pendiente</small></span>
            <span><b>{drafts.summary.drafts_rejected}</b><small>salidas rechazadas</small></span>
            <span><b>{drafts.summary.accepted_drafts}</b><small>aceptados</small></span>
            <code>{drafts.summary.model} · {humanize(drafts.summary.endpoint_scope)} · intento {drafts.summary.attempt_number}/{drafts.summary.maximum_attempts_per_queue}</code>
          </div>
          <div className="draft-list">
            {drafts.drafts.length ? drafts.drafts.slice(0, 4).map((draft) => (
              <article key={draft.task_id}>
                <i><Icon name="evidence" /></i>
                <span><b>{draft.research_question}</b><small>{draft.ticker} · {draft.observations.length} observaciones citadas</small><p>{draft.overview}</p></span>
                <Pill tone="warn">Sin revisar</Pill>
              </article>
            )) : <EmptyState icon="evidence" title="Aún no hay borradores locales" detail="La cola permanece intacta hasta una corrida explícita del worker." />}
          </div>
        </div>
        <p className="draft-rule"><Icon name="shield" /> Los borradores no completan tareas, no cambian tesis y no se convierten en recomendaciones. Internet externo, credenciales, bróker y órdenes permanecen en cero.</p>
      </Card>
      <Card className="span-12 review-bench-card">
        <CardHeader eyebrow="Human Review Bench v0.13" title="Medimos utilidad, no confianza ciega" aside={<Pill tone={reviewState.mode === "live" ? "good" : "warn"}>{reviewState.mode === "live" ? "API" : "Demo"}</Pill>} />
        <div className="review-bench-layout">
          <div className="review-metrics">
            <span><b>{reviewMetrics.reviews_total}</b><small>revisiones humanas</small></span>
            <span><b>{reviewMetrics.useful_reviews}</b><small>útiles</small></span>
            <span><b>{reviewMetrics.needs_revision_reviews}</b><small>requieren ajuste</small></span>
            <span><b>{reviewMetrics.rejected_reviews}</b><small>rechazadas</small></span>
            <span><b>{reviewMetrics.total_minutes_saved}</b><small>minutos ahorrados</small></span>
          </div>
          {latestReview ? (
            <article className="latest-review">
              <i><Icon name="evidence" /></i>
              <span><b>{latestReview.ticker ?? "Atlas"} · {humanize(latestReview.verdict)}</b><small>Citas {humanize(latestReview.citation_check)} · relevancia {humanize(latestReview.relevance_check)} · hechos {humanize(latestReview.factual_check)}</small><p>{latestReview.minutes_saved} minutos declarados como ahorro humano.</p></span>
              <Pill tone={latestReview.verdict === "useful" ? "good" : latestReview.verdict === "rejected" ? "warn" : "purple"}>{humanize(latestReview.verdict)}</Pill>
            </article>
          ) : (
            <EmptyState icon="evidence" title="Esperando tu primera evaluación" detail="Atlas no calificará sus propios borradores. Una persona debe revisar citas, relevancia y hechos." />
          )}
        </div>
        <p className="review-rule"><Icon name="shield" /> Registrar utilidad no acepta el borrador ni completa su tarea. Hasta 10 revisiones, cualquier tasa permanece como muestra insuficiente.</p>
      </Card>
      <Card className="span-12 audit-card">
        <div><span className="eyebrow">Política de producto</span><h2>Escalamos capacidad, no riesgo silencioso.</h2></div>
        <p>Los futuros flujos mutables exigirán permisos separados, confirmación humana, idempotencia y auditoría propia.</p>
        <Pill tone="purple">Batch Planner v0.15</Pill>
      </Card>
    </div>
  );
}

export function App() {
  const [page, setPage] = useState<PageId>(() => currentPage());
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const statusState = useRemoteData(atlasApi.status, demoStatus);
  const watchlistState = useRemoteData(atlasApi.watchlist, demoWatchlist);

  useEffect(() => {
    const onHashChange = () => setPage(currentPage());
    window.addEventListener("hashchange", onHashChange);
    if (!window.location.hash) navigate("overview");
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const mode: DataMode = statusState.mode === "live" && watchlistState.mode === "live" ? "live" : "demo";
  const pageContent = (() => {
    switch (page) {
      case "watchlist": return <WatchlistPage watchlist={watchlistState.data} />;
      case "company": return <CompanyPage watchlist={watchlistState.data} />;
      case "quant": return <QuantPage />;
      case "world": return <WorldIntelligencePage />;
      case "evidence": return <EvidencePage watchlist={watchlistState.data} />;
      case "operations": return <OperationsPage status={statusState.data} />;
      default: return <OverviewPage status={statusState.data} watchlist={watchlistState.data} mode={mode} loading={statusState.loading || watchlistState.loading} />;
    }
  })();

  return (
    <div className="app-shell">
      <Sidebar page={page} open={sidebarOpen} onClose={() => setSidebarOpen(false)} />
      {sidebarOpen ? <button className="sidebar-backdrop" onClick={() => setSidebarOpen(false)} aria-label="Cerrar navegación" /> : null}
      <main>
        <Topbar page={page} onMenu={() => setSidebarOpen(true)} />
        <SafetyStrip mode={mode} apiHealthy={mode === "live"} />
        {mode === "demo" ? <div className="demo-notice"><Icon name="pulse" /><span><b>Vista de demostración.</b> Inicia <code>.\scripts\run-api.ps1</code> para usar los artefactos reales de Atlas.</span></div> : null}
        <div className="page-content">{pageContent}</div>
        <footer><span>Atlas Forensic Terminal</span><span>Local-first · Reproducible · Research only</span></footer>
      </main>
    </div>
  );
}
