import { useCallback, useEffect, useRef, useState } from "react";
import { atlasApi } from "./api";
import { ago, day, duration } from "./format";
import { useApi } from "./hooks";
import { CompanyScreen } from "./screens/Company";
import { JobsScreen } from "./screens/Jobs";
import { LabScreen, labStateText } from "./screens/Lab";
import { MonitorScreen } from "./screens/Monitor";
import { Phase4Screen } from "./screens/Phase4";
import { QuantScreen } from "./screens/Quant";
import { WorldScreen } from "./screens/World";
import type { ActivityResponse } from "./types";
import { PAGES, readRoute } from "./navigation";
import type { PageId } from "./navigation";
import { AppNavigation } from "./components/AppNavigation";
import { MethodReferences } from "./components/MethodReferences";
import { LibraryScreen } from "./screens/Library";
import { EconomicBrainScreen } from "./screens/EconomicBrain";

import { frozenPage } from "./projectFocus";
import { FocusHome } from "./screens/FocusHome";
import { PostmakerScreen } from "./screens/Postmaker";

const JOB_ALIASES: Record<string, string> = {
  datos: "prices", precios: "prices", prices: "prices",
  quant: "ops", ops: "ops",
  fase4: "phase4", f4: "phase4", phase4: "phase4",
  ciclo: "cycle", todo: "cycle", cycle: "cycle",
  mundo: "world", world: "world",
};

const readHash = () => readRoute(window.location.hash);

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
  const blocked = frozenPage(route.page, frozen);
  const activityState = useApi(atlasApi.activity, "activity", fastPoll ? 1500 : 5000);
  const activity = activityState.data;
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

  const runJob = useCallback(async (jobId: string) => {
    if (frozen) {
      setMessage({text: "Trabajos heredados congelados. Atlas prioriza el monitor TES.", bad: true});
      return;
    }
    try {
      const { run } = await atlasApi.runJob(jobId);
      setMessage({ text: `Lanzado: ${run.label}. Salida en vivo en Trabajos.`, bad: false });
      setFastPoll(true);
      go("jobs");
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "No se pudo lanzar el trabajo.", bad: true });
    }
  }, [go, frozen]);

  const execute = (raw: string) => {
    const text = raw.trim().toLowerCase();
    if (!text) return;
    setCommand("");
    if (text === "?" || text === "ayuda" || text === "help") {
      if (frozen) {
        setMessage({text: "mon, biblioteca, postmaker y job abren las áreas activas · teclas 1, 8, 0, 7 y / · módulos heredados congelados", bad: false});
        return;
      }
      setMessage({ text: "Ticker (AAPL) abre la empresa · mon, emp, qnt, lab, f4, mundo, job, biblioteca, brain cambian de pantalla · run datos | quant | fase4 | ciclo | mundo lanza un trabajo · teclas 1-9 y /", bad: false });
      return;
    }
    const symbol = rows.find((row) => row.symbol.toLowerCase() === text);
    if (symbol) return go("company", symbol.symbol);
    const page = PAGES.find((item) => item.aliases.includes(text) || text === item.shortcut);
    if (page) return go(page.id);
    const launch = /^(run|correr)\s+(\S+)$/.exec(text);
    if (launch) {
      const jobId = JOB_ALIASES[launch[2]];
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
      const target = PAGES.find((page) => page.shortcut === event.key);
      if (target) go(target.id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  const canRun = !frozen && !!activity?.jobs_enabled && !working;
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
            placeholder="Ticker o comando ( / para escribir, ? ayuda )" aria-label="Línea de comandos" />
        </form>
        <ActivityBadge activity={activity} error={activityState.error} onOpen={(page) => go(page)} />
        <span className={`px ${stale ? "down" : "up"}`} title="Fecha del precio más reciente guardado">
          {frozen ? "TES · fuentes pendientes" : <>precios {day(latestPrice)}{stale ? " · atrasados" : ""}</>}
        </span>
      </header>
      {message ? <div className={`command-message ${message.bad ? "down" : ""}`} role="status">{message.text}<button aria-label="Cerrar mensaje" onClick={() => setMessage(null)}>×</button></div> : null}
      <main>
        <header className="page-heading"><div><h1>{frozen && route.page === "monitor" ? "Monitor TES" : currentPage.label}</h1><p>{frozen && route.page === "monitor" ? "Renta fija colombiana · monitor semanal y pronósticos verificables." : currentPage.description}</p></div>{route.page === "library" ? <button onClick={() => window.history.length > 1 ? window.history.back() : go("monitor")}>Volver</button> : <a href={`#/library?module=${route.page}`}>Ver fundamentos ↗</a>}</header>
        {route.page === "monitor" && frozen ? <FocusHome focus={focusState.data} /> : null}
        {blocked ? <section className="panel"><p role="status">Módulo congelado durante ocho semanas. Se conservan código, pruebas e historial.</p><a href="#/monitor">Volver al monitor TES</a></section> : null}
        {route.page === "postmaker" ? <PostmakerScreen /> : null}
        {route.page === "monitor" && !frozen ? <MonitorScreen monitor={monitor} activity={activity} onOpen={(symbol) => go("company", symbol)} onRun={runJob} /> : null}
        {route.page === "company" && !blocked ? <CompanyScreen ticker={activeTicker} rows={rows} onSelect={(symbol) => go("company", symbol)} /> : null}
        {route.page === "quant" ? <QuantScreen reloadKey={reloadKey} /> : null}
        {route.page === "lab" && !blocked ? <LabScreen lab={activity?.lab ?? null} reloadKey={reloadKey} /> : null}
        {route.page === "phase4" ?<Phase4Screen reloadKey={reloadKey} canRun={canRun} onRun={runJob} /> : null}
        {route.page === "world" && !blocked ? <WorldScreen reloadKey={reloadKey} canRun={canRun} onRun={runJob} /> : null}
        {route.page === "jobs" ? <JobsScreen activity={frozen && activity ? {...activity, jobs_enabled: false} : activity} onRun={runJob} reloadKey={reloadKey} /> : null}
        {route.page === "economic-brain" && !blocked ? <EconomicBrainScreen reloadKey={reloadKey} /> : null}
        {route.page === "library" ? <LibraryScreen paperId={route.paperId} versionHash={route.versionHash} page={route.pdfPage} moduleFilter={route.moduleFilter} onNavigate={openPaper} /> : null}
        {!frozen && route.page !== "library" && route.page !== "postmaker" ? <MethodReferences module={route.page} /> : null}
      </main>
      <footer>Análisis educativo, no asesoría de inversión · Sin bróker ni órdenes · Atlas v0.27.1</footer>
      </div>
    </div>
  );
}
