import { useCallback, useEffect, useRef, useState } from "react";
import { atlasApi } from "./api";
import { ago, day, duration } from "./format";
import { useApi } from "./hooks";
import type { ApiState } from "./hooks";
import { CompanyScreen } from "./screens/Company";
import { JobsScreen } from "./screens/Jobs";
import { LabScreen, labStateText } from "./screens/Lab";
import { MonitorScreen } from "./screens/Monitor";
import { Phase4Screen } from "./screens/Phase4";
import { QuantScreen } from "./screens/Quant";
import { WorldScreen } from "./screens/World";
import type { ActivityResponse } from "./types";
import type { TesSummary } from "./tesTypes";
import { PAGES, readRoute, resolvePage, resolveShortcut } from "./navigation";
import type { PageId } from "./navigation";
import { AppNavigation } from "./components/AppNavigation";
import { MethodReferences } from "./components/MethodReferences";
import { LibraryScreen } from "./screens/Library";
import { EconomicBrainScreen } from "./screens/EconomicBrain";

import { frozenPage, visiblePageIds } from "./projectFocus";
import { FocusHome } from "./screens/FocusHome";
import { CurveScreen } from "./screens/Curve";
import { BondScreen } from "./screens/Bond";
import { InflationScreen } from "./screens/Inflation";
import { EventsScreen } from "./screens/Events";
import { CatalogScreen } from "./screens/Catalog";
import { PublishScreen } from "./screens/Publish";

// Trabajos TES: siempre disponibles. El servidor decide si se ejecutan.
const TES_JOB_ALIASES: Record<string, string> = {
  datos: "tes-update", update: "tes-update",
  analitica: "tes-build", "analítica": "tes-build", build: "tes-build",
  monitor: "tes-monitor",
  exportar: "tes-export", export: "tes-export",
  semanal: "tes-weekly", weekly: "tes-weekly",
};
// Trabajos heredados: solo se nombran cuando el congelamiento está desactivado.
const LEGACY_JOB_ALIASES: Record<string, string> = {
  precios: "prices", prices: "prices",
  quant: "ops", ops: "ops",
  fase4: "phase4", f4: "phase4", phase4: "phase4",
  ciclo: "cycle", todo: "cycle", cycle: "cycle",
  mundo: "world", world: "world",
};

const readHash = () => readRoute(window.location.hash);

/** Estado de los datos TES en el encabezado: fecha del dato, atraso en días hábiles y si el monitor es borrador. */
function TesBadge({ summary, onOpen }: { summary: ApiState<TesSummary>; onOpen: (page: PageId) => void }) {
  const data = summary.data;
  if (!data) {
    return <button className="px down" onClick={() => onOpen("monitor")} title={summary.error ?? undefined}>{summary.loading ? "TES …" : "TES sin datos"}</button>;
  }
  const behind = data.business_days_behind;
  return (
    <button className={`px ${data.stale ? "down" : "up"}`} onClick={() => onOpen("monitor")} title="Último dato de la curva TES y atraso en días hábiles">
      TES {data.data_date ?? "sin fecha"}{typeof behind === "number" ? ` · ${behind} d háb. de atraso` : ""}
      {!data.publication.reviewed ? <> · <span className="badge-draft">BORRADOR</span></> : null}
    </button>
  );
}

/** The one place that answers "is Atlas doing something right now?". */
function ActivityBadge({ activity, error, onOpen }: { activity: ActivityResponse | null; error: string | null; onOpen: (page: PageId) => void }) {
  const onClick = () => onOpen("jobs");
  if (!activity) return <button className="activity down" onClick={onClick}>● SIN CONEXIÓN{error ? ` · ${error}` : ""}</button>;
  const lab = labStateText(activity.lab);
  if (activity.running) {
    const run = activity.running;
    const step = run.steps[run.step_index];
    return (
      <button className="activity running" onClick={onClick} title="Ver la salida en vivo">
        <i className="pulse" /> TRABAJANDO · {run.label} · paso {run.step_index + 1}/{run.steps.length} {step ? `(${step.label})` : ""} · {duration(run.elapsed_seconds)}
      </button>
    );
  }
  if (activity.state === "external") {
    return <button className="activity running" onClick={onClick}><i className="pulse" /> TRABAJANDO · tarea programada {activity.external_running.join(", ")}</button>;
  }
  if (lab.working) {
    return (
      <button className="activity researching" onClick={() => onOpen("lab")} title="Ver el laboratorio">
        <i className="pulse" /> INVESTIGANDO · {activity.lab.current?.name} · faltan {activity.lab.pending} de {activity.lab.space}
      </button>
    );
  }
  const last = activity.last_finished;
  const next = activity.scheduled.map((task) => task.next_run).filter((value): value is string => !!value).sort()[0];
  return (
    <button className="activity idle" onClick={onClick} title="Ver trabajos">
      ○ QUIETO · {lab.text}
      {last ? <> · último trabajo: {last.label} <span className={last.status === "succeeded" ? "up" : "down"}>{last.status === "succeeded" ? "bien" : "falló"}</span> {ago(last.finished_at)}</> : null}
      {next ? <> · próxima tarea {ago(next)}</> : null}
    </button>
  );
}

export function App() {
  const [route, setRoute] = useState(readHash);
  const [ticker, setTicker] = useState<string | null>(null);
  const [command, setCommand] = useState("");
  const [message, setMessage] = useState<{ text: string; bad: boolean } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [fastPoll, setFastPoll] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const focusState = useApi(atlasApi.projectFocus);
  const frozen = focusState.data?.freeze_legacy ?? true;
  const visible = visiblePageIds(frozen);
  const blocked = frozenPage(route.page, frozen);
  const activityState = useApi(atlasApi.activity, "activity", fastPoll ? 1500 : 5000);
  const activity = activityState.data;
  const summary = useApi(atlasApi.tesSummary, reloadKey, 60000);
  const analytics = useApi(atlasApi.tesAnalytics, reloadKey, 60000);
  const monitor = useApi(atlasApi.monitor, reloadKey, 60000, !!focusState.data && !frozen);
  const rows = monitor.data?.rows ?? [];
  const working = activity ? activity.state !== "idle" : false;

  // When a job ends, every screen reloads its data once.
  const wasWorking = useRef(false);
  useEffect(() => {
    setFastPoll(working);
    if (wasWorking.current && !working) setReloadKey((key) => key + 1);
    wasWorking.current = working;
  }, [working]);

  const go = useCallback((page: PageId, nextTicker?: string) => {
    window.location.hash = nextTicker ? `/${page}/${nextTicker}` : `/${page}`;
  }, []);
  useEffect(() => {
    const onHash = () => setRoute(readHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => { if (route.ticker) setTicker(route.ticker); }, [route.ticker]);
  const activeTicker = ticker ?? rows[0]?.symbol ?? "AAPL";

  // El servidor es la autoridad: si un trabajo está congelado o no se puede correr, devuelve el motivo.
  const runJob = useCallback(async (jobId: string) => {
    try {
      const { run } = await atlasApi.runJob(jobId);
      setMessage({ text: `Lanzado: ${run.label}. Salida en vivo en Trabajos.`, bad: false });
      setFastPoll(true);
      go("jobs");
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "No se pudo lanzar el trabajo.", bad: true });
    }
  }, [go]);

  const execute = (raw: string) => {
    const text = raw.trim().toLowerCase();
    if (!text) return;
    setCommand("");
    if (text === "?" || text === "ayuda" || text === "help") {
      const pages = PAGES.filter((page) => visible.includes(page.id) && page.shortcut !== "").map((page) => `${page.shortcut} ${page.aliases[0]}`).join(" · ");
      setMessage({
        text: frozen
          ? `Páginas: ${pages} · run datos | analitica | monitor | exportar | semanal lanza un trabajo TES · / escribe · Esc cierra`
          : `Ticker (AAPL) abre la empresa · páginas: ${pages}, emp, qnt, lab, f4, mundo, brain · run datos | analitica | monitor | exportar | semanal | precios | quant | fase4 | ciclo | mundo lanza un trabajo · / escribe`,
        bad: false,
      });
      return;
    }
    const symbol = frozen ? undefined : rows.find((row) => row.symbol.toLowerCase() === text);
    if (symbol) return go("company", symbol.symbol);
    const page = resolvePage(text, visible);
    if (page) return go(page.id);
    const launch = /^(run|correr)\s+(\S+)$/.exec(text);
    if (launch) {
      const jobId = TES_JOB_ALIASES[launch[2]] ?? (frozen ? undefined : LEGACY_JOB_ALIASES[launch[2]]);
      if (jobId) return void runJob(jobId);
    }
    setMessage({ text: `No entiendo «${raw.trim()}». Escribe ? para ver los comandos.`, bad: true });
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLInputElement || event.target instanceof HTMLSelectElement || event.target instanceof HTMLTextAreaElement;
      if (event.key === "Escape") { input.current?.blur(); setMessage(null); return; }
      if (typing || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === "/") { event.preventDefault(); input.current?.focus(); return; }
      const target = resolveShortcut(event.key, visible);
      if (target) go(target.id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, visible.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  const canRun = !!activity?.jobs_enabled && !working;
  const latestPrice = rows.map((row) => row.last_date).filter((value): value is string => !!value).sort().pop();
  const stale = rows.some((row) => (row.sessions_behind ?? 0) > 0);
  const currentPage = PAGES.find((page) => page.id === route.page)!;
  const openPaper = useCallback((paper: string, hash?: string, page = 1) => {
    window.location.hash = `/library/${paper}${hash ? `/${hash}/${page}` : ""}`;
  }, []);

  if (!focusState.data) return <main className="stack"><h1>Atlas · renta fija colombiana</h1><p role="status">{focusState.error ?? "Comprobando configuración…"}</p><p>Análisis educativo, no asesoría de inversión.</p></main>;

  return (
    <div className="shell">
      <AppNavigation activePage={route.page} onOpen={go} frozen={frozen} />
      <div className="workspace">
      <header className="bar">
        <form onSubmit={(event) => { event.preventDefault(); execute(command); }}>
          <input ref={input} value={command} onChange={(event) => setCommand(event.target.value)} spellCheck={false}
            placeholder="Comando TES: curva, bono, run datos… ( / escribir, ? ayuda )" aria-label="Línea de comandos" />
        </form>
        <ActivityBadge activity={activity} error={activityState.error} onOpen={(page) => go(page)} />
        <span className="px-group">
          <TesBadge summary={summary} onOpen={go} />
          {frozen ? null : <span className={`px ${stale ? "down" : "up"}`} title="Fecha del precio más reciente guardado"> precios {day(latestPrice)}{stale ? " · atrasados" : ""}</span>}
        </span>
      </header>
      {message ? <div className={`command-message ${message.bad ? "down" : ""}`} role="status">{message.text}<button aria-label="Cerrar mensaje" onClick={() => setMessage(null)}>×</button></div> : null}
      <main>
        <header className="page-heading"><div><h1>{currentPage.label}</h1><p>{currentPage.description}</p></div>{route.page === "library" ? <button onClick={() => window.history.length > 1 ? window.history.back() : go("monitor")}>Volver</button> : <a href={`#/library?module=${route.page}`}>Ver fundamentos ↗</a>}</header>
        {blocked ? <section className="panel"><p role="status">Módulo congelado durante ocho semanas. Se conservan código, pruebas e historial.</p><a href="#/monitor">Volver al monitor TES</a></section> : null}
        {route.page === "monitor" ? <FocusHome summary={summary} analytics={analytics} canRun={canRun} onRun={runJob} /> : null}
        {route.page === "monitor" && !frozen ? <MonitorScreen monitor={monitor} activity={activity} onOpen={(symbol) => go("company", symbol)} onRun={runJob} /> : null}
        {route.page === "curva" ? <CurveScreen analytics={analytics} /> : null}
        {route.page === "bono" ? <BondScreen analytics={analytics} /> : null}
        {route.page === "inflacion" ? <InflationScreen analytics={analytics} /> : null}
        {route.page === "eventos" ? <EventsScreen analytics={analytics} /> : null}
        {route.page === "catalogo" ? <CatalogScreen product={route.product} instance={route.instance} /> : null}
        {route.page === "publicar" ? <PublishScreen summary={summary} canRun={canRun} onRun={runJob} /> : null}
        {route.page === "company" && !blocked ? <CompanyScreen ticker={activeTicker} rows={rows} onSelect={(symbol) => go("company", symbol)} /> : null}
        {route.page === "quant" ? <QuantScreen reloadKey={reloadKey} /> : null}
        {route.page === "lab" && !blocked ? <LabScreen lab={activity?.lab ?? null} reloadKey={reloadKey} /> : null}
        {route.page === "phase4" ? <Phase4Screen reloadKey={reloadKey} canRun={canRun && !frozen} onRun={runJob} /> : null}
        {route.page === "world" && !blocked ? <WorldScreen reloadKey={reloadKey} canRun={canRun} onRun={runJob} /> : null}
        {route.page === "jobs" ? <JobsScreen activity={activity} onRun={runJob} frozen={frozen} /> : null}
        {route.page === "economic-brain" && !blocked ? <EconomicBrainScreen reloadKey={reloadKey} /> : null}
        {route.page === "library" ? <LibraryScreen paperId={route.paperId} versionHash={route.versionHash} page={route.pdfPage} moduleFilter={route.moduleFilter} onNavigate={openPaper} /> : null}
        {!frozen && ["company", "quant", "lab", "phase4", "world", "economic-brain", "monitor", "jobs"].includes(route.page) ? <MethodReferences module={route.page} /> : null}
      </main>
      <footer>Análisis educativo, no asesoría de inversión · Sin bróker ni órdenes · Atlas v0.28.0</footer>
      </div>
    </div>
  );
}
